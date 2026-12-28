"""Observe Qdrant and embedding operations at the existing client boundaries."""

from functools import lru_cache, wraps
from time import perf_counter

from src.retrieval_audit import ACTIVE, CONTEXT, audit_scope, json_bytes


def serializable(value):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {k: serializable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [serializable(item) for item in value]
    if hasattr(value, "indices") and hasattr(value, "values"):
        return {"indices": list(value.indices), "values": list(value.values)}
    if hasattr(value, "__dict__"):
        return serializable(vars(value))
    return value


def qdrant_wire(request, send):
    audit = ACTIVE.get()
    if audit is None:
        return send(request)
    start = perf_counter()
    response = None
    error = None
    try:
        response = send(request)
        return response
    except Exception as exc:
        error = type(exc).__name__
        raise
    finally:
        audit.emit(
            "qdrant_http", method=request.method, path=request.url.path,
            parameters={key: value for key, value in request.url.params.multi_items()
                        if key in {"timeout", "consistency", "shard_key"}},
            request=audit.content(request.content, "qdrant-request") if request.content else None,
            response=audit.content(response.content, "qdrant-response") if response is not None else None,
            http_status=response.status_code if response is not None else None,
            exception=error, duration_seconds=perf_counter() - start,
        )


def instrument_qdrant(client):
    try:
        api = client.http.client
    except (AttributeError, NotImplementedError):
        api = None
    if api is not None:
        api.add_middleware(qdrant_wire)
    query = getattr(client, "query_points", None)
    if not callable(query):
        return

    @wraps(query)
    def observed(*args, **kwargs):
        audit = ACTIVE.get()
        if audit is None:
            return query(*args, **kwargs)
        query_id = audit.identify()
        start = perf_counter()
        response = None
        error = None
        with audit_scope(qdrant_query_id=query_id):
            try:
                response = query(*args, **kwargs)
                return response
            except Exception as exc:
                error = type(exc).__name__
                raise
            finally:
                points = (
                    [{"occurrence": f"{query_id}:{position}", "point": serializable(point)}
                     for position, point in enumerate(response.points)] if response is not None else []
                )
                audit.emit(
                    "qdrant_query", query_id=query_id, exception=error,
                    duration_seconds=perf_counter() - start, server_bounded=True,
                    request=audit.content(json_bytes(serializable({"args": args, "kwargs": kwargs})), "qdrant-sdk-request"),
                    points=audit.content(json_bytes(points), "qdrant-sdk-points"),
                    point_count=len(points), hybrid_prefetch_ranks="not_returned" if kwargs.get("prefetch") else None,
                )
    client.query_points = observed


def instrument_ollama_wire(embedding):
    """Use the same existing HTTP client, recording only embedding exchanges."""
    native = getattr(embedding, "client", None) or getattr(embedding, "_client", None)
    client = getattr(native, "_client", None)
    hooks = getattr(client, "event_hooks", None)
    if not isinstance(hooks, dict) or getattr(client, "_costlink_observed", False):
        return

    def receive(response):
        audit = ACTIVE.get()
        if audit is None or not response.request.url.path.endswith(("/api/embed", "/api/embeddings")):
            return
        # The SDK already consumes this non-streamed response. httpx retains the bytes.
        response.read()
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        audit.emit(
            "ollama_embedding_http", path=response.request.url.path, status=response.status_code,
            request=audit.content(response.request.content, "embedding-request"),
            response=audit.content(response.content, "embedding-response"),
            prompt_eval_count=payload.get("prompt_eval_count"),
            truncation_indicator=payload.get("truncated"),
        )

    hooks["response"].append(receive)
    client._costlink_observed = True


def embedding_with_audit(embed, kind, *, maxsize=None):
    """Wrap the existing query operation. An explicit cache size preserves its previous LRU."""
    generation = 0

    @wraps(embed)
    def physical(text):
        nonlocal generation
        generation += 1
        audit = ACTIVE.get()
        if audit is None:
            return embed(text), None
        start = perf_counter()
        encoded = None
        error = None
        call_id = audit.identify()
        with audit_scope(embedding_call_id=call_id, embedding_kind=kind):
            try:
                encoded = embed(text)
            except Exception as exc:
                error = type(exc).__name__
                raise
            finally:
                audit.emit(
                    "embedding_physical", call_id=call_id, text=text, characters=len(text),
                    duration_seconds=perf_counter() - start, exception=error,
                    vector=audit.content(json_bytes(serializable(encoded)), "query-embedding") if encoded is not None else None,
                    token_and_truncation_evidence="from_provider_if_present",
                )
        return encoded, {"run_id": audit.run_id, "call_id": call_id}

    execution = lru_cache(maxsize=maxsize)(physical) if maxsize is not None else physical

    @wraps(embed)
    def logical(text):
        audit = ACTIVE.get()
        start = perf_counter() if audit is not None else None
        before = generation
        encoded, origin = execution(text)
        if audit is not None and maxsize is not None:
            audit.emit(
                "embedding_logical", embedding_kind=kind, origin=origin, cache_hit=generation == before,
                text=text, duration_seconds=perf_counter() - start,
                vector=audit.content(json_bytes(serializable(encoded)), "query-embedding"),
            )
        return encoded
    logical._uncached_embedding = embed
    return logical
