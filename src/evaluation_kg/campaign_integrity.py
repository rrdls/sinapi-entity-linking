"""Gate completion on linked evidence produced by the new campaign."""

import gzip
import json
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from decision_audit import KG_STAGES
from evaluation_kg.benchmark_artifacts import digest_file, read_result
from evaluation_kg.service_decisions import _decision


def reference_path(root, relative):
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root.resolve()):
        raise ValueError("Referência fora da campanha")
    return candidate


def file_stamp(path):
    value = path.stat()
    return value.st_size, value.st_mtime_ns, value.st_ctime_ns


@lru_cache(maxsize=32768)
def uncompressed_identity(path, stamp):
    size = 0
    digest = sha256()
    with gzip.open(path, "rb") as stream:
        while data := stream.read(1024 * 1024):
            size += len(data)
            digest.update(data)
    return digest.hexdigest(), size


def content_links(value):
    if isinstance(value, dict):
        if {"path", "sha256", "bytes", "kind"} <= value.keys():
            yield value
        else:
            for child in value.values():
                yield from content_links(child)
    elif isinstance(value, list):
        for child in value:
            yield from content_links(child)


@lru_cache(maxsize=256)
def read_journal(path, stamp):
    links = {}
    linked_calls = set()
    origins = {}
    seen = set()
    digest = digest_file(path)
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        count = 0
        for count, line in enumerate(stream, start=1):
            event = json.loads(line)
            if count == 1:
                opening = event
                run_id = opening["id"].split(":", 1)[0]
            event_id = event["id"]
            if not event_id.startswith(run_id + ":") or event_id in seen:
                raise ValueError("Identidade de evento divergente")
            seen.add(event_id)
            origin = event.get("origin")
            if (event["type"] in ("sparql_logical", "embedding_logical") and origin
                    and origin["run_id"] != run_id):
                origins[origin["run_id"], origin.get("query_id") or origin["call_id"]] = event["type"]
            if event["type"] == "linked_model_call":
                linked_calls.add(event["call_id"])
            for link in content_links(event):
                ident = link["path"]
                values = link["sha256"], link["bytes"]
                if ident in links and links[ident] != values:
                    raise ValueError("Identidade de conteúdo divergente")
                links[ident] = values
    if count < 2 or opening["type"] != "run" or event["type"] != "end":
        raise ValueError("Diário incompleto")
    if event["execution_status"] != "completed" or event["audit_errors"]:
        raise ValueError("Diário não concluído")
    return digest, count, opening, links, linked_calls, origins


def check_journal(root, ref, result, condition):
    if ref["status"] != "recorded" or ref["events"] != f"runs/{ref['run_id']}.jsonl.gz":
        raise ValueError("Identidade do diário ausente")
    path = reference_path(root, ref["events"])
    digest, count, opening, links, linked_calls, origins = read_journal(path, file_stamp(path))
    if (digest != ref["sha256"] or count != ref["event_count"]
            or opening["id"].split(":")[0] != ref["run_id"]
            or opening["service_id"] != result["chunk_id"] or opening["model"] != condition["model_key"]
            or opening["method"] != condition["method"] or condition["k"] not in opening["limits"]):
        raise ValueError("Diário divergente da condição")
    for relative, values in links.items():
        source = reference_path(root, relative)
        if uncompressed_identity(source, file_stamp(source)) != values:
            raise ValueError("Conteúdo do diário divergente")
    for (run_id, event_id), kind in origins.items():
        path = reference_path(root, f"runs/{run_id}.jsonl.gz")
        event = cache_origin(path, file_stamp(path), event_id, kind)
        for link in content_links(event):
            source = reference_path(root, link["path"])
            if uncompressed_identity(source, file_stamp(source)) != (link["sha256"], link["bytes"]):
                raise ValueError("Conteúdo de origem do cache divergente")
    return linked_calls


@lru_cache(maxsize=2048)
def cache_origin(path, stamp, event_id, kind):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for event in map(json.loads, stream):
            if kind == "sparql_logical" and event["type"] == "sparql_query" and event["id"] == event_id:
                return event
            if kind == "embedding_logical" and event["type"] == "embedding_physical" and event["call_id"] == event_id:
                return event
    raise ValueError("Origem física de cache ausente")


def receipt_path(campaign, model, receipt):
    name = Path(receipt)
    return reference_path(campaign, Path(model) / "http" / name.parent.name / name.name)


@lru_cache(maxsize=8192)
def read_wire(path, stamp):
    return digest_file(path)


def verify_attempt(path, attempt, call_id, campaign_id):
    receipt = read_result(path)
    prefix = path.name.removesuffix("-receipt.json")
    reservation = read_result(path.with_name(prefix + "-reservation.json"))
    if not receipt or not reservation:
        raise ValueError("Recibo ou reserva ausente")
    for key, expected in (("attempt_id", attempt["attempt_id"]), ("call_id", call_id),
                          ("campaign_id", campaign_id)):
        if receipt.get(key) != expected or reservation.get(key) != expected:
            raise ValueError(f"Vínculo HTTP divergente: {key}")
    if receipt.get("http") != attempt["status"] or receipt.get("response_id") != attempt.get("response_id"):
        raise ValueError("Rastro e recibo HTTP divergentes")
    request = path.with_name(prefix + "-request.json")
    if read_wire(request, file_stamp(request)) != reservation["wire_body_sha256"]:
        raise ValueError("Corpo da requisição divergente")
    if receipt.get("http") is not None:
        body = path.with_name(prefix + ("-response.json" if receipt["exact_response_json"] else "-response.bin"))
        if read_wire(body, file_stamp(body)) != receipt["received_body_sha256"]:
            raise ValueError("Corpo da resposta divergente")
        if read_result(path.with_name(prefix + "-response.json")) is None:
            raise ValueError("Resposta JSON indisponível")
    elif not receipt.get("transport_error"):
        raise ValueError("Tentativa sem resposta e sem erro de transporte")


def validate_evidence(result, result_path, condition):
    """Return portable trace/attempt references only after verifying required records."""
    reference = result["trace"]
    if not reference.get("enabled") or reference.get("write_error"):
        raise ValueError("Rastro obrigatório indisponível")
    campaign = result_path.resolve().parents[4]
    expected_ref = (campaign / result_path.parents[3].name / result_path.parents[2].name
                    / "traces" / result_path.parent.name / result_path.name)
    trace_path = reference_path(campaign, reference["campaign_relative_path"])
    if (trace_path != expected_ref or result_path.parents[3].name != condition["model_slug"]
            or digest_file(trace_path) != reference["sha256"]):
        raise ValueError("Rastro divergente do resultado")
    trace = read_result(trace_path)
    meta = trace["metadata"]
    method = condition["method"]
    k_key = "limit_candidates" if method == "chain-kg" else "top_k"
    if (trace["trace_id"] != reference["trace_id"] or trace["status"] != result["status"]
            or meta["chunk_id"] != result["chunk_id"] or meta["model_key"] != condition["model_key"]
            or result["model_key"] != condition["model_key"] or result[k_key] != condition["k"]
            or meta[k_key] != condition["k"]
            or (method != "chain-kg" and (result["retrieval_mode"] != method or meta["retrieval_mode"] != method))):
        raise ValueError("Identidade do rastro diverge da condição experimental")
    if result["status"] == "success" and _decision(result)[0] not in {"answered", "empty"}:
        raise ValueError("Resultado funcional inválido")
    evidence = trace["retrieval_evidence"]
    journal_root = reference_path(campaign, "retrieval-audit")
    if (trace_path.parent / evidence["root_relative_to_trace"]).resolve() != journal_root:
        raise ValueError("Referência relativa ao diário divergente")
    linked_calls = check_journal(journal_root, evidence, result, condition)

    required = set(KG_STAGES) if method == "chain-kg" else {"retrieval_qdrant", "llm_rerank"}
    if result["status"] == "success" and not required <= {s["step"] for s in trace["steps"]}:
        raise ValueError("Rastro com etapas obrigatórias ausentes")
    attempts = {}
    final_stage = "global_disambiguation" if method == "chain-kg" else "llm_rerank"
    finals = []
    for order, step in enumerate(trace["steps"]):
        if step["index"] != order:
            raise ValueError("Sequência de etapas divergente")
        if step["step"] == "retrieval_qdrant" and step["output"]:
            precomputed = step["output"].get("precomputed_retrieval")
            if not precomputed:
                raise ValueError("Diário obrigatório da recuperação pré-computada ausente")
            check_journal(journal_root, precomputed, result, condition)
        decision = step.get("decision_audit")
        if step["step"] == final_stage:
            finals.append(decision)
        if decision is None:
            continue
        if decision["execution_status"] == "not_executed":
            if not decision.get("reason") or decision.get("http_attempts"):
                raise ValueError("Etapa não executada sem motivo ou com chamadas")
            continue
        if decision["call_id"] not in linked_calls:
            raise ValueError("Chamada do rastro ausente no diário de eventos")
        if decision["execution_status"] == "completed" and not decision.get("interpreted_http_attempt_id"):
            raise ValueError("Resposta interpretada sem tentativa associada")
        for attempt in decision.get("http_attempts", []):
            path = receipt_path(campaign, condition["model_slug"], attempt["receipt"])
            lane = "chain-kg" if method == "chain-kg" else "baseline"
            if path.parent.name != f"{lane}-{result['chunk_id']}":
                raise ValueError("Tentativa HTTP de outra origem")
            original_call = attempt["source_call_id"] if attempt.get("reused") else decision["call_id"]
            verify_attempt(path, attempt, original_call, condition["campaign_id"])
            attempts[attempt["attempt_id"]] = path.relative_to(campaign).as_posix()
        returned = decision.get("returned_http_attempt_id")
        interpreted = decision.get("interpreted_http_attempt_id")
        local_ids = {a["attempt_id"] for a in decision.get("http_attempts", [])}
        if (returned and returned not in local_ids) or (interpreted and interpreted != returned):
            raise ValueError("Resposta interpretada diverge das tentativas da etapa")
    if result["status"] == "success" and (len(finals) != 1 or finals[0] is None):
        raise ValueError("Etapa final sem registro de execução ou dispensa")
    return {"trace": trace_path.relative_to(campaign).as_posix(), "attempts": attempts}



def receipt_inventory(campaign, campaign_id, linked):
    """Separate physical failures with known outcomes from unresolved or foreign attempts."""
    seen = set()
    for path in sorted(campaign.glob("*/http/*/*-reservation.json")):
        reservation = read_result(path)
        receipt_path = path.with_name(path.name.replace("-reservation", "-receipt"))
        receipt = read_result(receipt_path)
        if not reservation or not receipt or receipt.get("physical_send_outcome") == "uncertain":
            raise ValueError(f"Resultado físico indeterminado: {path.relative_to(campaign)}")
        attempt = receipt["attempt_id"]
        relative = receipt_path.relative_to(campaign).as_posix()
        if (attempt in seen or receipt.get("campaign_id") != campaign_id or reservation.get("campaign_id") != campaign_id
                or reservation.get("attempt_id") != attempt
                or (attempt in linked and linked[attempt] != relative)):
            raise ValueError("Tentativa física duplicada, de outra campanha ou divergente")
        if receipt.get("http") == 200 and not receipt.get("failure") and attempt not in linked:
            raise ValueError("Resposta concluída sem associação a um resultado da campanha")
        verify_attempt(receipt_path, {"attempt_id": attempt, "status": receipt["http"],
                                     "response_id": receipt.get("response_id")},
                       receipt["call_id"], campaign_id)
        seen.add(attempt)
        yield relative, receipt, attempt in linked
    if set(linked) - seen:
        raise ValueError("Há tentativas associadas sem reserva e recibo")
