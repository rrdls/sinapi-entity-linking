"""Gate completion on linked evidence produced by the new campaign."""

import gzip
import json
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from config.models import MODELS
from decision_audit import KG_STAGES, attribute_diagnostic_issues, capture_parsed, diagnostic_references, identity
from evaluation_kg.campaign_consumption import reported_tokens
from evaluation_kg.campaign_response import completion_status, completion_usage, recorded_cost, response_model, response_profile
from disambiguation_prompt_common import format_disambiguation_candidates
from evaluation_kg.benchmark_artifacts import digest_file, read_result
from evaluation_kg.service_decisions import _decision, inadmissible_codes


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


@lru_cache(maxsize=32)
def read_journal(path, stamp):
    links = {}
    linked_calls = {}
    lineage = defaultdict(list)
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
                if event["call_id"] in linked_calls:
                    raise ValueError("Chamada duplicada no diário")
                linked_calls[event["call_id"]] = event
            if event["type"] in {
                "branch_formed", "branch_retrieval", "sparql_query", "sparql_logical", "candidate_search",
                "candidate_cut", "final_model_candidates", "final_baseline_candidates", "qdrant_query",
                "qdrant_http", "baseline_candidate_conversion", "baseline_final_documents", "stage_not_executed",
                "candidate_without_query_origin",
            }:
                if event["type"] == "sparql_query":
                    event["sparql"] = bool(event.get("sparql"))
                lineage[event["type"]].append(event)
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
    return digest, count, opening, links, linked_calls, origins, lineage


def check_journal(root, ref, result, condition):
    if ref["status"] != "recorded" or ref["events"] != f"runs/{ref['run_id']}.jsonl.gz":
        raise ValueError("Identidade do diário ausente")
    path = reference_path(root, ref["events"])
    digest, count, opening, links, linked_calls, origins, lineage = read_journal(path, file_stamp(path))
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
    for query in lineage["sparql_query"]:
        status = query["status"]
        if not query.get("sparql") or status not in {"completed", "empty", "failed"}:
            raise ValueError("Consulta SPARQL sem execução identificada")
        if status == "failed":
            if not query.get("error_type") or (query.get("http_status") is not None and not query.get("response")):
                raise ValueError("Falha SPARQL sem motivo")
            continue
        response = query.get("response")
        if not response or response["kind"] != "sparql-response":
            raise ValueError("Consulta SPARQL sem resposta bruta")
        body = reference_path(root, response["path"])
        if rdf_row_count(body, file_stamp(body)) != query["row_count"] or (status == "empty") != (query["row_count"] == 0):
            raise ValueError("Contagem RDF divergente da resposta bruta")
    return linked_calls, lineage


@lru_cache(maxsize=8192)
def rdf_row_count(path, stamp):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return len(json.load(stream).get("results", {}).get("bindings", []))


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
    if (receipt.get("stage") != reservation.get("stage") or receipt.get("invocation") != reservation.get("invocation")
            or receipt.get("hash") != reservation.get("hash")
            or receipt.get("lifecycle") != reservation.get("lifecycle")):
        raise ValueError("Etapa HTTP divergente da reserva")
    request = path.with_name(prefix + "-request.json")
    if (request.stat().st_size != reservation["wire_body_bytes"]
            or read_wire(request, file_stamp(request)) != reservation["wire_body_sha256"]):
        raise ValueError("Corpo da requisição divergente")
    wire = read_result(request)
    schema = wire["response_format"]["json_schema"]
    if (schema["name"] != reservation["stage"] or (reservation.get("invocation") or [None])[0] != schema["name"]
            or sha256(json.dumps(wire, sort_keys=True, ensure_ascii=False).encode()).hexdigest() != reservation["hash"]):
        raise ValueError("Esquema da requisição diverge da etapa registrada")
    if receipt.get("physical_send_outcome") == "not_started":
        if (receipt["http"] is not None or receipt["charged_usd"] != 0
                or any(path.with_name(prefix + suffix).exists() for suffix in
                       ("-send.json", "-received.json", "-response.json", "-response.bin"))):
            raise ValueError("Reserva sem envio apresenta evidência de envio ou cobrança")
        return reservation, wire, None
    if reservation.get("lifecycle") in (2, 3):
        send = read_result(path.with_name(prefix + "-send.json"))
        received = read_result(path.with_name(prefix + "-received.json"))
        if send != {"attempt_id": attempt["attempt_id"], "state": "send_started"}:
            raise ValueError("Marco de envio ausente ou divergente")
        if receipt["http"] is not None and (not received or received.get("state") != "response_received"
                or received["attempt_id"] != attempt["attempt_id"]
                or received["received_body_sha256"] != receipt["received_body_sha256"]
                or received["http"] != receipt["original_http"]
                or received["reported_cost_usd"] != receipt["reported_cost_usd"]
                or received["cost_status"] != receipt["cost_status"]):
            raise ValueError("Marco de recebimento ausente ou divergente")
    payload = None
    if receipt.get("http") is not None:
        body = path.with_name(prefix + ("-response.json" if receipt["exact_response_json"] else "-response.bin"))
        if read_wire(body, file_stamp(body)) != receipt["received_body_sha256"]:
            raise ValueError("Corpo da resposta divergente")
        payload = read_result(path.with_name(prefix + "-response.json"))
        if not receipt["exact_response_json"]:
            raw = body.read_bytes()
            try:
                decoded = json.loads(raw)
            except (UnicodeError, ValueError):
                decoded = {"non_json": raw.decode(receipt.get("response_encoding") or "utf-8", errors="replace")}
            else:
                if not isinstance(decoded, dict):
                    decoded = {"unexpected_payload": decoded}
            if payload != decoded:
                raise ValueError("Representação da resposta diverge do corpo bruto")
        if (payload is None or receipt.get("response_id") != payload.get("id")
                or receipt.get("response_model") != payload.get("model")
                or receipt.get("provider") != payload.get("provider")):
            raise ValueError("Resposta original diverge dos identificadores do recibo")
        usage = completion_usage(payload)
        choices = payload.get("choices") or []
        finish = [item.get("finish_reason") for item in choices if isinstance(item, dict)] if isinstance(choices, list) else []
        if (json.dumps(usage, sort_keys=True) != json.dumps(receipt.get("usage"), sort_keys=True)
                or finish != receipt.get("finish")):
            raise ValueError("Telemetria ou encerramento do recibo diverge da resposta original")
        status, failure = completion_status(receipt["original_http"], payload, schema,
                                            functional=reservation.get("lifecycle") == 3)
        cost, cost_status, charged = recorded_cost(status, failure, usage, reservation["bound"],
                                                   conservative=reservation.get("conservative_cost", False))
        if (status != receipt["http"] or failure != receipt.get("failure")
                or cost != receipt.get("reported_cost_usd") or charged != receipt["charged_usd"]
                or ("cost_status" in receipt and cost_status != receipt["cost_status"])):
            raise ValueError("Cobrança ou estado técnico diverge da resposta original")
    elif receipt.get("physical_send_outcome") == "uncertain":
        if (reservation.get("lifecycle") != 3 or receipt.get("transport_error") not in {
                "ReadError", "ReadTimeout", "WriteError", "WriteTimeout", "RemoteProtocolError", "CloseError",
        } or receipt.get("cost_status") != "unknown" or receipt.get("reported_cost_usd") is not None
                or receipt.get("response_id") is not None or receipt["charged_usd"] != reservation["bound"]
                or receipt["reservation_usd"] != reservation["bound"] or receipt["usage"] or receipt.get("finish")
                or any(path.with_name(prefix + suffix).exists() for suffix in
                       ("-received.json", "-response.json", "-response.bin"))):
            raise ValueError("Evidências da interrupção de transporte inconsistentes")
    elif (receipt.get("physical_send_outcome") != "connection_failed"
          or receipt.get("transport_error") not in ("ConnectError", "ConnectTimeout", "PoolTimeout")
          or receipt["charged_usd"] != 0 or receipt["usage"] or receipt.get("finish")
          or any(path.with_name(prefix + suffix).exists() for suffix in ("-received.json", "-response.json", "-response.bin"))):
        raise ValueError("Tentativa sem resposta e sem falha de conexão comprovada")
    return reservation, wire, payload


SCHEMAS = dict(zip(KG_STAGES, (
    "SinapiClassClassificationResult", "FunctionalGroupClassificationResult", "CadernoClassificationResult",
    "ClassComponentResolutionResult", "AttributeResolutionResult", "DisambiguationResultTop1",
))) | {"llm_rerank": "BaselineRerankResultTop1"}
SELECTION_KEYS = dict(zip(KG_STAGES, ("classes", "groups", "items", "component_candidates", None, "candidates")))
SELECTION_KEYS["llm_rerank"] = "candidates"


def wire_text(wire):
    blocks = []
    for message in wire["messages"]:
        content = message.get("content")
        if isinstance(content, str):
            blocks.append(content)
        elif isinstance(content, list):
            blocks.extend(block["text"] for block in content if block.get("type") == "text")
    return "".join(blocks)


def validate_wire_step(step, decision, link, reservation, wire, raw, interpreted, model):
    name = step["step"]
    scope = link["scope"]
    invocation = reservation.get("invocation") or []
    if (reservation["stage"] != SCHEMAS[name] or wire is None or wire["model"] != model
            or invocation[:7] != [SCHEMAS[name], *[scope.get(field) for field in (
                "method", "k", "classes", "group_id", "caderno", "normalized_component",
            )]]
            or wire_text(wire) != step.get("prompt")):
        raise ValueError("Requisição HTTP não corresponde à etapa do rastro")
    if interpreted:
        if raw is None:
            raise ValueError("Resposta interpretada sem corpo")
        profile = response_profile(SCHEMAS[name], wire["response_format"]["json_schema"])
        parsed = response_model(SCHEMAS[name], profile).model_validate_json(raw["choices"][0]["message"]["content"])
        expected = {}
        attribute_stage = name == "attribute_resolution"
        capture_parsed(expected, parsed, None, attributes=attribute_stage, profile=profile)
        if (expected["structured_response"] != decision["structured_response"]
                or expected["diagnostic"] != decision.get("diagnostic")
                or expected.get("diagnostic_profile") != decision.get("diagnostic_profile")
                or expected.get("diagnostic_applicable") != decision.get("diagnostic_applicable")
                or expected["functional_parse"] != decision.get("functional_parse")):
            raise ValueError("Seleção ou diagnóstico diverge da resposta original")
        issues = expected["diagnostic_issues"]
        if attribute_stage:
            issues.extend(attribute_diagnostic_issues(expected["diagnostic"], {(a.name, a.value) for a in parsed.attributes}))
        elif decision.get("selection"):
            selection = decision["selection"]
            judged, reference_issues = diagnostic_references(
                expected["diagnostic"], set(map(tuple, selection["offered"])), set(map(tuple, selection["indicated"])),
            )
            issues.extend(reference_issues)
            if selection["without_individual_assessment"] != [row for row in selection["offered"] if tuple(row) not in judged]:
                raise ValueError("Cobertura diagnóstica diverge da resposta original")
        known_tokens = reported_tokens(completion_usage(raw))
        for call in step.get("token_usage_calls", []):
            if call.get("has_usage") and any(call.get(field) != value for field, value in known_tokens.items()):
                raise ValueError("Uso atribuído no rastro diverge dos tokens informados na resposta")
        status = "incomplete_or_inconsistent" if issues else "complete" if expected["diagnostic"] is not None else "unavailable"
        if json.loads(json.dumps(issues)) != decision.get("diagnostic_issues") or status != decision.get("diagnostic_status"):
            raise ValueError("Validade diagnóstica diverge da resposta original")


def validate_selection(step, decision):
    checks = decision.get("program_checks")
    if not checks or any(not check.get("rule") or not isinstance(check.get("operations"), list) for check in checks):
        raise ValueError("Conferência programática obrigatória ausente")
    selection = decision.get("selection")
    if selection is None:
        if step["step"] != "attribute_resolution":
            raise ValueError("Relação decisória obrigatória ausente")
        return
    fields = selection["identity_fields"]
    offered = selection["offered"]
    indicated = selection["indicated"]
    accepted = selection["accepted"]
    if selection["not_indicated"] != [item for item in offered if item not in indicated]:
        raise ValueError("Alternativas não indicadas divergentes")
    key = SELECTION_KEYS[step["step"]]
    source = decision["structured_response"]
    source_values = source.get(key)
    functional = decision["functional_result"]
    accepted_values = functional.get(key) if isinstance(functional, dict) else functional
    if step["step"] == "functional_group_classification":
        # The selector visits the list first and then the singular field, even
        # when both fields contain the same indication.
        source_values = list(source_values or [])
        if source.get("group") is not None:
            source_values.append(source["group"])
    for rows, identities in ((source_values, indicated), (accepted_values, accepted)):
        if rows is not None and [list(identity(row, fields)) for row in rows] != identities:
            raise ValueError("Identificadores decisórios divergentes da resposta interpretada ou validada")
    # A identificação do grupo pode ser preenchida pelo catálogo quando a resposta o omite.
    for row in accepted:
        if not any(all(not part or part == value for part, value in zip(option, row)) for option in offered):
            raise ValueError("Alternativa aceita sem correspondência nas opções apresentadas")


def object_json(root, descriptor):
    with gzip.open(reference_path(root, descriptor["path"]), "rt", encoding="utf-8") as stream:
        return json.load(stream)


def baseline_retrieval(root, lineage, precomputed, expected, condition, *, requires_http=False):
    conversions = lineage["baseline_candidate_conversion"]
    if (len(conversions) != 1 or conversions[0].get("input_is_precomputed") is not True
            or object_json(root, conversions[0]["candidates"]) != expected):
        raise ValueError("Conversão das composições da baseline divergente")
    queries = precomputed["qdrant_query"]
    final = precomputed["baseline_final_documents"]
    if not queries or len(final) != 1 or queries[-1]["exception"] is not None:
        raise ValueError("Recuperação Qdrant sem consulta concluída ou lista final")
    query = queries[-1]
    failed = queries[:-1]
    attempt_keys = ("collection", "mode", "k")
    if (len({attempt["query_id"] for attempt in queries}) != len(queries)
            or any(attempt["scope"].get("qdrant_query_id") != attempt["query_id"] for attempt in queries)
            or any(not attempt["exception"] or attempt["point_count"] != 0
                   or object_json(root, attempt["points"]) != []
                   or attempt["request"] != query["request"]
                   or any(attempt["scope"].get(key) != query["scope"].get(key) for key in attempt_keys)
                   for attempt in failed)):
        raise ValueError("Retentativas do Qdrant divergentes da consulta concluída")
    request = object_json(root, query["request"])
    points = object_json(root, query["points"])
    if (query["scope"].get("k") != condition["k"] or final[0]["scope"].get("mode") != condition["method"]
            or final[0]["scope"] != {key: value for key, value in query["scope"].items()
                                     if key != "qdrant_query_id"}
            or not request or request["kwargs"].get("collection_name") != query["scope"]["collection"]
            or len(points) != query["point_count"]):
        raise ValueError("Parâmetros ou pontos do Qdrant divergentes")
    if requires_http and not precomputed["qdrant_http"]:
        raise ValueError("Recuperação Qdrant remota sem registro HTTP")
    validate_qdrant_http(root, precomputed["qdrant_http"], query, request, points, failed=failed)
    from langchain_core.documents import Document
    from semantic_baseline.pipeline import _candidate_from_document
    from sinapi.qdrant_simple import deduplicate_documents

    documents = object_json(root, final[0]["documents"])
    retrieved = [entry["point"] for entry in points]
    if condition["method"] == "hybrid":
        retrieved.sort(key=lambda point: (-point["score"], str(point["id"])))
    from_points = [
        Document(page_content=(point["payload"] or {}).get("page_content", ""),
                 metadata={**((point["payload"] or {}).get("metadata") or {}),
                           "_id": point["id"], "_collection_name": query["scope"]["collection"]})
        for point in retrieved
    ]
    from_points, _ = deduplicate_documents(from_points, limit=condition["k"])
    if [doc.model_dump(mode="json") for doc in from_points] != documents:
        raise ValueError("Documentos recuperados divergem dos pontos retornados")
    if [_candidate_from_document(Document.model_validate(doc), rank=rank)
            for rank, doc in enumerate(documents, 1)] != expected:
        raise ValueError("Documentos recuperados divergem dos candidatos da baseline")


def validate_qdrant_http(root, events, query, request, points, *, failed=()):
    if not events:
        # The embedded Qdrant client yields SDK points without an HTTP exchange.
        return
    from qdrant_client.models import ScoredPoint

    collection_path = f"/collections/{query['scope']['collection']}"
    failed_by_id = {attempt["query_id"]: attempt for attempt in failed}
    failed_requests = {}
    completed_request = None
    completed = 0
    for event in events:
        method, path = event["method"], event["path"]
        response = event.get("response")
        payload = object_json(root, response) if event["http_status"] == 200 and response else None
        if method == "GET" and path == collection_path:
            if (event["scope"].get("qdrant_query_id") is not None or event.get("request")
                    or event["exception"] is not None or not isinstance(payload, dict)
                    or not isinstance(payload.get("result"), dict)
                    or not {"config", "points_count"} <= payload["result"].keys()):
                raise ValueError("Metadados HTTP da coleção Qdrant divergentes")
            continue
        if method != "POST" or path != f"{collection_path}/points/query" or not event.get("request"):
            raise ValueError("Resposta HTTP Qdrant sem ligação com a consulta")
        query_id = event["scope"].get("qdrant_query_id")
        if query_id in failed_by_id:
            if (event["scope"] != failed_by_id[query_id]["scope"] or query_id in failed_requests
                    or event["http_status"] == 200 or (response is None and not event["exception"])):
                raise ValueError("Resposta HTTP Qdrant divergente de uma tentativa malsucedida")
            failed_requests[query_id] = event["request"]
            continue
        if event["scope"] != query["scope"]:
            raise ValueError("Resposta HTTP Qdrant sem ligação com a consulta")
        if event["http_status"] != 200:
            if response is None and not event["exception"]:
                raise ValueError("Tentativa HTTP Qdrant sem resposta ou falha registrada")
            continue
        sent = object_json(root, event["request"])
        kwargs = request["kwargs"]
        if (not isinstance(payload, dict) or payload.get("status") != "ok"
                or event["exception"] is not None
                or any(sent.get(key) != kwargs.get(key) for key in ("limit", "using", "with_payload"))
                or [ScoredPoint.model_validate(point).model_dump(mode="json")
                    for point in payload["result"]["points"]] != [entry["point"] for entry in points]):
            raise ValueError("Resposta HTTP Qdrant divergente dos pontos retornados")
        completed += 1
        completed_request = event["request"]
    if (completed != 1 or failed_requests.keys() != failed_by_id.keys()
            or any(descriptor != completed_request for descriptor in failed_requests.values())):
        raise ValueError("Recuperação Qdrant sem resposta HTTP concluída e inequívoca")


def kg_final_candidates(root, lineage, k, item, linked_calls):
    recorded = item.get("candidates", [])
    formed = {e["branch_id"]: e for e in lineage["branch_formed"]}
    queries = {e["id"]: e for e in lineage["sparql_query"] + lineage["sparql_logical"]}
    searches = [e for e in lineage["candidate_search"] if e["scope"].get("k") == k]
    known = {e["id"]: e["candidate"] for e in lineage["candidate_without_query_origin"]}
    for search in searches:
        if search["query_id"] not in queries or not search["materialized"]:
            raise ValueError("Ocorrências sem consulta ou conteúdo associado")
        materialized = object_json(root, search["materialized"])
        occurrences = search["occurrence_order"]
        if (len(set(occurrences)) != len(materialized) or len(occurrences) != len(materialized)
                or set(search["before_limit"]) != set(occurrences)
                or search["retained"] + search["discarded"] != search["before_limit"]
                or any(identifier in known for identifier in occurrences)):
            raise ValueError("Ordem ou cardinalidade das ocorrências diverge da busca")
        known.update(zip(occurrences, materialized, strict=True))
    branches = {}
    for branch in lineage["branch_retrieval"]:
        if branch["scope"].get("k") != k:
            continue
        identifier = branch["branch_id"]
        if identifier in branches or identifier not in formed:
            raise ValueError("Recuperação sem ramificação inequívoca")
        if (any(query not in queries for field in ("expansion_queries", "initial_queries", "corrected_queries")
                for query in branch[field])
                or not set(branch["initial_occurrences"] + branch["used_occurrences"]) <= known.keys()):
            raise ValueError("Ramificação sem consultas ou ocorrências correspondentes")
        branches[identifier] = branch
    persisted_branches = item.get("component_branches", [])
    if set(formed) != set(branches) or len(persisted_branches) != len(branches):
        raise ValueError("Ramificação constituída sem evidência de recuperação")
    ordered_branches = sorted(branches.values(), key=lambda branch: branch["branch_order"])
    for branch, persisted in zip(ordered_branches, persisted_branches, strict=True):
        call = branch["attribute_call_id"]
        if ((branch["normalized_component"], branch["caderno"], branch["group_id"])
                != (persisted["normalized_component"], persisted["caderno"], persisted["grupo_funcional_id"])
                or branch["requested_before"] != persisted["extracted_attributes"]
                or branch["requested_after"] != persisted["attributes"]
                or call != (persisted.get("attribute_audit") or {}).get("call_id")
                or (call and (call not in linked_calls or linked_calls[call]["stage"] != "attribute_resolution"
                             or linked_calls[call]["scope"].get("branch_id") != branch["branch_id"]))):
            raise ValueError("Atributos ou identidade persistida da ramificação divergentes")
    relevant_cuts = [e for e in lineage["candidate_cut"] if e["scope"].get("k") == k]
    cuts = {e["branch_id"]: e for e in relevant_cuts if e["level"] == "branch"}
    consolidated = [e for e in relevant_cuts if e["level"] == "consolidation"]
    for identifier, branch in branches.items():
        cut = cuts.get(identifier)
        if cut is None or cut["input_occurrences"] != branch["used_occurrences"]:
            raise ValueError("Lista da ramificação diverge da recuperação")
    if set(cuts) != set(branches) or len(relevant_cuts) != len(cuts) + len(consolidated):
        raise ValueError("Cortes de candidatos ausentes ou duplicados")
    if (formed and len(consolidated) != 1) or len(consolidated) > 1:
        raise ValueError("Consolidação obrigatória ausente ou duplicada")
    if consolidated:
        cut = consolidated[0]
        if (cut["input_occurrences"] != [item for branch in ordered_branches
                                         for item in cuts[branch["branch_id"]]["retained"]]
                or [known[item] for item in cut["retained"]] != recorded
                or cut["limit"] != k):
            raise ValueError("Ocorrências consolidadas divergem da lista persistida")
    elif recorded:
        raise ValueError("Candidatos persistidos sem origem registrada")
    finals = [e for e in lineage["final_model_candidates"] if e["scope"].get("k") == k]
    if len(finals) > 1 or (finals and (not consolidated or finals[0]["occurrences"] != consolidated[0]["retained"])):
        raise ValueError("Lista da decisão final diverge da consolidação")
    return finals[0]["rendered_candidates"] if finals else None


def candidate_rendering(candidates, method):
    if method == "chain-kg":
        candidates = [dict(candidate, classe_sinapi=None, normalized_component=None) for candidate in candidates]
    return format_disambiguation_candidates(candidates)


def validate_final(result, condition, final, decisions, rendering, retrieved):
    item = next(iter(result["pipeline_result"]), {})
    pool = item.get("candidates", [])
    if condition["method"] != "chain-kg" and retrieved != pool:
        raise ValueError("Lista da baseline diverge da recuperação registrada")
    decision = decisions[0]
    if decision["execution_status"] == "not_executed":
        if pool or rendering is not None or _decision(result)[0] != "empty":
            raise ValueError("Decisão final dispensada apesar de haver candidatos ou seleção")
        return
    if decision["execution_status"] != "completed":
        raise ValueError("Resultado concluído com falha na etapa final")
    expected = candidate_rendering(pool, condition["method"])
    if not expected or rendering != expected or expected not in final["prompt"]:
        raise ValueError("Lista registrada diverge da lista ordenada apresentada ao modelo")
    selection = decision["selection"]
    offered = [[str(c.get("code", c.get("codigo_sinapi")))] for c in pool]
    if selection["offered"] != offered:
        raise ValueError("Códigos disponíveis divergem do registro decisório")
    validated = decision["functional_result"]["candidates"]
    if item["disambiguation"]["candidates"] != validated:
        raise ValueError("Decisão validada diverge da decisão persistida")
    rejected = inadmissible_codes(item)
    if rejected or _decision(result)[0] == "invalid_output":
        originals = [code for code, in selection["indicated"]]
        if not rejected or [code.strip() for code in originals] != rejected or validated:
            raise ValueError("Indicação inadmissível sem rejeição coerente")
        rejected_checks = [operation["original"].get("code")
                           for check in decision["program_checks"] for operation in check["operations"]
                           if operation["status"] == "rejected" and operation["reason"] == "codigo_nao_oferecido"
                           and operation.get("result") is None and isinstance(operation["original"], dict)]
        if rejected_checks != originals:
            raise ValueError("Indicação inadmissível sem rejeição programática registrada")


@lru_cache(maxsize=4096)
def reuse_records(path, stamp):
    with path.open(encoding="utf-8") as stream:
        return {entry["call_id"]: entry for entry in map(json.loads, stream)}


def verify_reuse(path, attempt, decision, reservation):
    log = path.parent / "reuses.jsonl"
    reuse = reuse_records(log, file_stamp(log)).get(decision["call_id"])
    if (not reuse or reuse["response"] != path.name or reuse["attempt_id"] != attempt["attempt_id"]
            or reuse["source_call_id"] != attempt["source_call_id"]
            or reuse["campaign_id"] != reservation["campaign_id"]
            or (reservation.get("lifecycle") == 3 and reuse.get("invocation") != reservation["invocation"])):
        raise ValueError("Reutilização sem evidência correspondente")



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
    if (result.get("condition") != condition or trace["trace_id"] != reference["trace_id"] or trace["status"] != result["status"]
            or meta["chunk_id"] != result["chunk_id"] or meta["model_key"] != condition["model_key"]
            or result["model_key"] != condition["model_key"] or result[k_key] != condition["k"]
            or meta[k_key] != condition["k"]
            or (method != "chain-kg" and (result["retrieval_mode"] != method or meta["retrieval_mode"] != method))):
        raise ValueError("Identidade do rastro diverge da condição experimental")
    evidence = trace["retrieval_evidence"]
    journal_root = reference_path(campaign, "retrieval-audit")
    if (trace_path.parent / evidence["root_relative_to_trace"]).resolve() != journal_root:
        raise ValueError("Referência relativa ao diário divergente")
    linked_calls, lineage = check_journal(journal_root, evidence, result, condition)

    required = set(KG_STAGES) if method == "chain-kg" else {"retrieval_qdrant", "llm_rerank"}
    if result["status"] == "success" and not required <= {s["step"] for s in trace["steps"]}:
        raise ValueError("Rastro com etapas obrigatórias ausentes")
    attempts = {}
    item = next(iter(result["pipeline_result"]), {})
    intermediate_fields = dict(zip(KG_STAGES[:4], (
        "sinapi_classification", "functional_group_classification", "caderno_classification", "component_resolution",
    )))
    final_stage = "global_disambiguation" if method == "chain-kg" else "llm_rerank"
    finals = []
    retrieved = []
    final_step = None
    for order, step in enumerate(trace["steps"]):
        if step["index"] != order:
            raise ValueError("Sequência de etapas divergente")
        if step["step"] == "retrieval_qdrant" and step["output"]:
            precomputed = step["output"].get("precomputed_retrieval")
            if not precomputed:
                raise ValueError("Diário obrigatório da recuperação pré-computada ausente")
            _, precomputed_lineage = check_journal(journal_root, precomputed, result, condition)
            retrieved = step["output"]["candidates"]
            baseline_retrieval(
                journal_root, lineage, precomputed_lineage, retrieved, condition,
                requires_http=(campaign / "index-archive" / "index-archive.json").is_file(),
            )
        decision = step.get("decision_audit")
        if step["step"] == final_stage:
            finals.append(decision)
            final_step = step
        if decision is None and step["step"] in required - {"retrieval_qdrant"}:
            raise ValueError("Etapa sem registro de decisão ou dispensa")
        if decision is None:
            continue
        if decision["execution_status"] == "not_executed":
            matching = [event for event in lineage["stage_not_executed"]
                        if event["stage"] == step["step"] and event["reason"] == decision.get("reason")
                        and event["scope"].get("k", condition["k"]) == condition["k"]]
            if not matching or not decision.get("reason") or decision.get("http_attempts"):
                raise ValueError("Etapa não executada sem motivo ou com chamadas")
            continue
        link = linked_calls.get(decision["call_id"])
        if (link is None or decision["stage"] != step["step"] or link["stage"] != step["step"]
                or link["scope"].get("k", condition["k"]) != condition["k"]):
            raise ValueError("Chamada do rastro ausente ou divergente no diário")
        if decision["execution_status"] == "completed":
            validate_selection(step, decision)
            if result["status"] == "success" and step["step"] in intermediate_fields:
                field = intermediate_fields[step["step"]]
                persisted = item[field]["selected"] if field == "component_resolution" else item[field]
                if decision["functional_result"] != persisted:
                    raise ValueError("Seleção intermediária validada diverge do resultado persistido")
            if step["step"] == "attribute_resolution" and decision["functional_result"] != step.get("catalog_validated_output"):
                raise ValueError("Conferência do atributo no catálogo diverge da decisão validada")
        if decision["execution_status"] == "completed" and not decision.get("interpreted_http_attempt_id"):
            raise ValueError("Resposta interpretada sem tentativa associada")
        for attempt in decision.get("http_attempts", []):
            path = receipt_path(campaign, condition["model_slug"], attempt["receipt"])
            lane = "chain-kg" if method == "chain-kg" else "baseline"
            if path.parent.name != f"{lane}-{result['chunk_id']}":
                raise ValueError("Tentativa HTTP de outra origem")
            original_call = attempt["source_call_id"] if attempt.get("reused") else decision["call_id"]
            reservation, wire, raw = verify_attempt(path, attempt, original_call, condition["campaign_id"])
            if attempt.get("reused"):
                verify_reuse(path, attempt, decision, reservation)
            validate_wire_step(step, decision, link, reservation, wire, raw,
                               attempt["attempt_id"] == decision.get("interpreted_http_attempt_id"),
                               MODELS[condition["model_key"]]["model"])
            attempts[attempt["attempt_id"]] = path.relative_to(campaign).as_posix()
        returned = decision.get("returned_http_attempt_id")
        interpreted = decision.get("interpreted_http_attempt_id")
        local_ids = {a["attempt_id"] for a in decision.get("http_attempts", [])}
        if (returned and returned not in local_ids) or (interpreted and interpreted != returned):
            raise ValueError("Resposta interpretada diverge das tentativas da etapa")
    if result["status"] == "success":
        usage = result.get("token_usage")
        if usage is not None and usage["calls"] != [call for step in trace["steps"] for call in step.get("token_usage_calls", [])]:
            raise ValueError("Chamadas atribuídas no resultado divergem do rastro")
        if len(finals) != 1 or finals[0] is None:
            raise ValueError("Etapa final sem registro de execução ou dispensa")
        if method == "chain-kg":
            rendering = kg_final_candidates(journal_root, lineage, condition["k"], item, linked_calls)
        else:
            baseline_renderings = lineage["final_baseline_candidates"]
            if len(baseline_renderings) > 1:
                raise ValueError("Registro duplicado da lista da baseline")
            rendering = baseline_renderings[0]["rendered_candidates"] if baseline_renderings else None
        validate_final(result, condition, final_step, finals, rendering, retrieved)
    return {"trace": trace_path.relative_to(campaign).as_posix(), "attempts": attempts}



def receipt_inventory(campaign, campaign_id, linked, *, retry_uncertain=False, retry_balance_denial=False):
    """Separate physical failures with known outcomes from unresolved or foreign attempts."""
    from evaluation_kg.campaign_resume import reconcile_attempts

    seen = set()
    for folder in sorted(campaign.glob("*/http/*")):
        if not folder.is_dir():
            continue
        for receipt_path, receipt, _, _ in reconcile_attempts(
                folder, campaign_id, recover_not_started=False, retry_uncertain=retry_uncertain,
                retry_balance_denial=retry_balance_denial):
            attempt = receipt["attempt_id"]
            relative = receipt_path.relative_to(campaign).as_posix()
            if attempt in seen or (attempt in linked and linked[attempt] != relative):
                raise ValueError("Tentativa física duplicada ou divergente")
            if receipt.get("http") == 200 and not receipt.get("failure") and attempt not in linked:
                raise ValueError("Resposta concluída sem associação a um resultado da campanha")
            seen.add(attempt)
            yield relative, receipt, attempt in linked
    if set(linked) - seen:
        raise ValueError("Há tentativas associadas sem reserva e recibo")
