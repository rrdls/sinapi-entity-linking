"""Run the frozen independent evaluation with a shared OpenRouter balance."""
import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
import fcntl
from hashlib import sha256
import json
import math
import multiprocessing
import os
from pathlib import Path
from shutil import disk_usage
import sys
from threading import RLock
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
from qdrant_client.http.exceptions import ResponseHandlingException

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / name) for name in ("campanha-modelos-20261126", "campanha-gemini-20261126")]
import executar as reference
import decision_audit
from executar_modelo import retrieve_with_retry
from orcamento import available_credit, credit_account
from disambiguation_prompt_common import service_input_context
from evidence_persistence import on_persistence_failure, required_write, sync_file
from decision_audit import ACTIVE_CALL, mark_returned_http_attempt, record_http_attempt
from src.retrieval_audit import ACTIVE as RETRIEVAL_AUDIT, CONTEXT as AUDIT_SCOPE, audit_run
from evaluation_kg.benchmark_artifacts import atomic_bytes, code_fingerprint, current_result, digest_file, read_result
from evaluation_kg.campaign_freeze import (
    GENERATION_RETRY_RECORD, MODEL_CAPACITY_RECORD, NANO_CAPACITY_RECORD, PARALLELISM_RECORD, PILOT_SERVICES,
    STORAGE_MARGIN_RECORD,
    freeze_execution, frozen_manifest, read_fixture,
)
from evaluation_kg.campaign_integrity import receipt_inventory
from evaluation_kg.campaign_resume import ATTEMPTS_PER_ROUND, RETRY_STATUS, UnsafeResume, reconcile_attempts, recover_response, recovery_scope
from evaluation_kg.campaign_response import completion_status, completion_usage, recorded_cost
from evaluation_kg.index_archive import archive_collection, scan_identity
from requests.exceptions import ConnectionError as RequestsConnectionError, Timeout as RequestsTimeout

ROOT = reference.ROOT
REGISTER = HERE / "REGISTRO-AVALIACAO-INDEPENDENTE.json"
WORK = ROOT / "dados-locais/campanha-independente-30-obras"
PROJECT = "30-obras-independentes"
RESERVE = .03
STOP_REASON = None
LOCAL_ADMISSION = RLock()
PARALLEL_BUDGET = None
PARALLEL_SETTINGS = None
PARALLEL_PLANS = None
NEW_CAMPAIGN = False
CAMPAIGN_ID = None
FROZEN_DIAGNOSTIC_PROFILE = None
FULL_OPERATION = None
PROVIDER_BLOCKS = set()
STORAGE_VOLUME = None
STORAGE_VOLUME_MIN_FREE_BYTES = None
GENERATION_RETRY = False
AUTHORIZED_USD = None
MIN_FREE_BYTES = 0
MIN_CREDIT_USD = RESERVE
STOP_REASONS = (None, "saldo", "http_401", "http_403", "http_404", "armazenamento", "integridade")
read = reference.read
write = reference.atomic_json


def checked(artifact):
    path = ROOT / artifact["caminho"]
    if digest_file(path) != artifact["sha256"]:
        raise ValueError(f"SHA-256 divergente: {path}")
    return path


def load_registered():
    receipt = read(REGISTER)
    if receipt["estado"] not in {"configuracao_experimental_fechada_antes_da_inferencia",
                                "configuracao_congelada_acervo_revisado"}:
        raise ValueError("Acervo independente em recomposição")
    for item in receipt["base_documental"].values():
        checked(item)
    impl = receipt["implementacao"]
    for path, digest in impl["arquivos_sha256"].items():
        checked({"caminho": path, "sha256": digest})
    checked(receipt["acervo"]["encerramento"])
    settings = receipt["configuracao"]
    infra = receipt["catalogo_e_indice"]
    native = reference.baseline
    graph = reference.GraphDBKGStore(reference.ENDPOINT).snapshot_provenance(settings["classes"])
    index = native._collection_identity(native.DEFAULT_QDRANT_URL, native.DEFAULT_COLLECTION,
                                        native.DEFAULT_DENSE_PROVIDER, native.DEFAULT_DENSE_MODEL, None)
    if graph != infra["graphdb"] or index != infra["qdrant_identidade"] or native.DEFAULT_COLLECTION != infra["qdrant_colecao"]:
        raise ValueError("Identidade do GraphDB ou Qdrant diverge do registro")
    rows = []
    for project, work in receipt["acervo"]["obras"].items():
        for origin, group in work["origens"].items():
            checked(group["integracao"])
            assert group["n"] > 0, (project, origin)
            chunks = [json.loads(line) for line in checked(group["entradas"]).read_text().splitlines() if line.strip()]
            golds = read(checked(group["gold"]))
            ids = set(group["ids"])
            assert len(ids) == len(chunks) == len(golds) == group["n"]
            assert {c["chunk_id"] for c in chunks} == {g["chunk_id"] for g in golds} == ids
            gold = {g["chunk_id"]: g for g in golds}
            for chunk in chunks:
                assert chunk["input_origin"] == origin and reference.chain.has_coded_gold(gold[chunk["chunk_id"]])
                rows.append(dict(chunk=chunk, gold=gold[chunk["chunk_id"]], project=project, region=work["regiao"]))
    assert len(rows) == len({row["chunk"]["chunk_id"] for row in rows}) == receipt["acervo"]["totais"]["total"]
    assert len({row["project"] for row in rows}) == 30
    assert dict(Counter(row["chunk"]["input_origin"] for row in rows)) == {
        k: v for k, v in receipt["acervo"]["totais"].items() if k != "total"
    }
    # Interleave works deterministically so a credit stop does not concentrate all records in one work.
    by_work = {work: [] for work in receipt["acervo"]["obras"]}
    for row in rows:
        by_work[row["project"]].append(row)
    rows = [items[i] for i in range(max(map(len, by_work.values()))) for items in by_work.values() if i < len(items)]
    assert settings["condicoes"] == len(settings["modelos"]) * len(settings["k"]) * len(settings["metodos"]) == 80
    assert settings["registros_planejados"] == len(rows) * settings["condicoes"]
    return receipt, rows, graph


def freeze_new_campaign(fixture, kg_path=None, endpoint=None, collection=None, *, enable_credit_refresh=False,
                        enable_lost_response_retry=False, enable_provider_block=False, enable_balance_retry=False,
                        enable_storage_margin=False):
    manifest = frozen_manifest(ROOT, fixture)
    receipt, _, rows = read_fixture(fixture)
    native = reference.baseline
    reference.ENDPOINT = endpoint or manifest["graph"]["graphdb_endpoint"]
    native.DEFAULT_COLLECTION = collection or manifest["collection"]
    if kg_path is not None and digest_file(kg_path) != manifest["index"]["seed"]["kg_sha256"]:
        raise ValueError("O catálogo informado não é o insumo definitivo do índice")
    with audit_run(WORK / "retrieval-audit", stage="campaign_graph_preflight") as audit:
        graph = reference.GraphDBKGStore(reference.ENDPOINT).snapshot_provenance(manifest["settings"]["classes"])
    if audit.reference["status"] != "recorded":
        raise ValueError("Arquivamento do snapshot GraphDB incompleto")
    index = native._collection_identity(native.DEFAULT_QDRANT_URL, native.DEFAULT_COLLECTION,
                                        native.DEFAULT_DENSE_PROVIDER, native.DEFAULT_DENSE_MODEL, None)
    if index is None:
        raise ValueError("Não foi possível identificar a coleção Qdrant")
    stamp = freeze_execution(WORK, manifest, graph, index, native.DEFAULT_COLLECTION,
                             enable_credit_refresh=enable_credit_refresh,
                             enable_lost_response_retry=enable_lost_response_retry, enable_provider_block=enable_provider_block,
                             enable_balance_retry=enable_balance_retry, enable_storage_margin=enable_storage_margin)
    archive = WORK / "index-archive"
    metadata = archive / "index-archive.json"
    if metadata.exists():
        index_evidence = read(metadata)
        for name in ("archive", "points", "codes"):
            pointer = index_evidence[name]
            if digest_file(archive / Path(pointer["path"]).name) != pointer["sha256"]:
                raise ValueError(f"Arquivo do índice divergente: {name}")
    else:
        snapshot_digest = graph["kg_snapshot_sha256"]
        graph_snapshot = WORK / "retrieval-audit" / "objects" / snapshot_digest[:2] / f"{snapshot_digest}.gz"
        index_evidence = archive_collection(native.DEFAULT_QDRANT_URL, native.DEFAULT_COLLECTION, archive,
                                            classes=manifest["settings"]["classes"], graph_snapshot=graph_snapshot,
                                            embedding_identity=index["seed"])
    observed_points = scan_identity(native.DEFAULT_QDRANT_URL, native.DEFAULT_COLLECTION)
    if (observed_points != index_evidence["points"]["canonical_scan_sha256"]
            or index_evidence["collection"] != native.DEFAULT_COLLECTION
            or index_evidence["points_count"] != index["points_count"]
            or index_evidence["graph_snapshot_sha256"] != graph["kg_snapshot_sha256"]
            or index_evidence["eligible_codes_match"] is not True
            or index_evidence["embedding_identity"] != index["seed"]):
        raise ValueError("O índice arquivado não representa o mesmo recorte de composições do grafo")
    write(WORK / "identidades-infraestrutura.json", {
        "campaign_id": stamp["campaign_id"], "graph_journal": audit.reference,
        "index_manifest": {"path": "index-archive/index-archive.json", "sha256": digest_file(metadata)},
        "points_verified_sha256": observed_points,
    })
    return receipt, rows, graph, stamp


def validate_service_inputs(rows, register_sha=None):
    failures = []
    for row in rows:
        chunk = row["chunk"]
        try:
            with service_input_context(chunk["text"]):
                pass
        except ValueError as error:
            failures.append(dict(chunk_id=chunk["chunk_id"], origin=chunk["input_origin"],
                                 project=row["project"], error=str(error)))
    path = WORK / "validacao-entradas.json"
    write(path, dict(registro_sha256=register_sha or digest_file(REGISTER), total=len(rows), falhas=failures))
    if failures:
        raise ValueError(f"{len(failures)}/{len(rows)} entradas violam o contrato do serviço-alvo. Veja {path}.")


def request_body(request, model):
    body = json.loads(request.content)
    assert body["model"] == model["model"]
    assert body["max_tokens"] == model["max_tokens"] and body["reasoning"] == model["reasoning"]
    assert body.get("service_tier") == model.get("service_tier")
    assert body["temperature"] == 0
    assert body["provider"].get("require_parameters") is True
    if "temperature" not in model:
        del body["temperature"]
    body["provider"].update(model["provider"])
    assert body["provider"] == model["provider"]
    body["usage"] = {"include": True}
    if model["model_key"] == "gemini-3.1-flash-lite":
        reference.cache_catalog_prefix(body)
    return body


def reusable_response(payload, body):
    return completion_status(200, payload, body["response_format"]["json_schema"]) == (200, None)


def stop(reason):
    global STOP_REASON
    if PARALLEL_BUDGET is not None:
        PARALLEL_BUDGET.record_stop(reason)
    with LOCAL_ADMISSION:
        if STOP_REASON is None:
            STOP_REASON = reason
        reference.STOP.set()


def guard_persistence():
    on_persistence_failure((lambda: stop("armazenamento")) if CAMPAIGN_ID else None)


def provider_denied(http, original_http, failure):
    return http == 403 and original_http == 200 and failure == "provider_error"


def remember_provider_block(folder, invocation):
    family, service = folder.name.split("-", 1) if folder.name.startswith("baseline-") else (
        "chain-kg", folder.name.removeprefix("chain-kg-"),
    )
    method, k = invocation[1:3]
    if family == "chain-kg":
        method = "chain-kg"
    PROVIDER_BLOCKS.add((folder.parent.parent.name, service, method, k))


def provider_blocked(identifier, plan):
    condition = (plan or {}).get("condition")
    if not FULL_OPERATION or not condition:
        return False
    prefix = condition["model_slug"], identifier, condition["method"]
    return (*prefix, condition["k"]) in PROVIDER_BLOCKS or (*prefix, None) in PROVIDER_BLOCKS


def recovery_policy():
    return {"retry_uncertain": bool(FULL_OPERATION), "retry_balance_denial": bool(FULL_OPERATION)}


class Budget(reference.Budget):
    def __init__(self, cap=None):
        self.cap = cap
        self.spent = 0.
        self.inflight = 0.
        if CAMPAIGN_ID:
            for lane in sorted(WORK.glob("*/http/*")):
                if lane.is_dir():
                    for _, record, reservation, _ in reconcile_attempts(lane, CAMPAIGN_ID, **recovery_policy()):
                        self.spent += record["charged_usd"]
                        if FULL_OPERATION and provider_denied(record["http"], record.get("original_http"), record.get("failure")):
                            remember_provider_block(lane, reservation["invocation"])
        else:
            for path in WORK.glob("*/http/*/*-reservation.json"):
                receipt = path.with_name(path.name.replace("-reservation", "-receipt"))
                self.spent += read(receipt)["charged_usd"] if receipt.exists() else read(path)["bound"]

    def reserve(self, bound):
        with LOCAL_ADMISSION, reference.LOCK:
            if reference.STOP.is_set():
                raise RuntimeError("Campanha interrompida")
            if self.spent + bound > self.cap:
                stop("saldo")
                raise RuntimeError("Saldo insuficiente para reservar a próxima chamada")
            if self.spent + self.inflight + bound > self.cap:
                return False
            self.inflight += bound
            return True


class SharedBudget:
    """Use one cap and one set of call reservations across the model processes."""

    def __init__(self, context, initial_spend, cap, *, refresh_credit=False):
        self.values = context.Array("d", [initial_spend, 0., cap, 0.])
        self.reason = context.Value("i", 0)
        self.event = context.Event()
        self.refresh_requested = context.Event() if refresh_credit else None

    @property
    def spent(self):
        return self.values[0]

    def tighten(self, cap):
        with self.values.get_lock():
            self.values[2] = min(self.values[2], cap)

    def apply_credit(self, cap):
        with self.values.get_lock():
            self.values[2] = cap
            waiting_bound = self.values[3]
            self.values[3] = 0.
            self.refresh_requested.clear()
            if waiting_bound and self.spent + waiting_bound > cap:
                self.record_stop("saldo")

    def record_stop(self, reason):
        with self.values.get_lock(), self.reason.get_lock():
            if not self.reason.value:
                self.reason.value = STOP_REASONS.index(reason)
            self.event.set()

    def reserve(self, bound):
        with self.values.get_lock():
            if self.event.is_set():
                raise RuntimeError("Campanha interrompida")
            spent, inflight, cap, _ = self.values[:]
            if spent + bound > cap:
                if self.refresh_requested is not None:
                    self.values[3] = max(self.values[3], bound)
                    self.refresh_requested.set()
                    return False
                stop("saldo")
                raise RuntimeError("Saldo insuficiente para reservar a próxima chamada")
            if spent + inflight + bound > cap:
                return False
            self.values[1] += bound
            return True

    def settle(self, bound, charged):
        with self.values.get_lock():
            self.values[1] -= bound
            self.values[0] += charged


def storage_available():
    if disk_usage(WORK).free < MIN_FREE_BYTES:
        return False
    if STORAGE_VOLUME is None:
        return True
    try:
        margin = STORAGE_VOLUME_MIN_FREE_BYTES if STORAGE_VOLUME_MIN_FREE_BYTES is not None else MIN_FREE_BYTES
        return os.path.ismount(STORAGE_VOLUME) and disk_usage(STORAGE_VOLUME).free >= margin
    except OSError:
        return False


class Transport(reference.Capture):
    """Persist reservations and receipts in the same layout used by previous campaigns."""

    def __init__(self, folder, budget, reuse_identical=False):
        if CAMPAIGN_ID:
            try:
                reconcile_attempts(folder, CAMPAIGN_ID, **recovery_policy())
            except UnsafeResume:
                stop("integridade")
                raise
        super().__init__(folder, budget, reuse_identical)

    def cache_usage(self, response):
        if CAMPAIGN_ID:
            try:
                payload = response.json()
            except ValueError:
                return {}
            usage = payload.get("usage") if isinstance(payload, dict) else None
            return usage if isinstance(usage, dict) else {}
        return super().cache_usage(response)

    def send_recorded(self, request, body, digest, invocation=None, *, retry_round=1):
        if MIN_CREDIT_USD > RESERVE and (body.get("tools") or body.get("plugins") or body.get("web_search_options")):
            stop("integridade")
            raise UnsafeResume("Requisição do piloto inclui serviços fora da reserva autorizada")
        if CAMPAIGN_ID and not storage_available():
            stop("armazenamento")
            raise RuntimeError("Espaço livre inferior à margem autorizada")
        rates = self.model["provider"]["max_price"]
        model_key = self.model["model_key"]
        cache_write = {"qwen3.8-flash": .20, "gemini-3.1-flash-lite": .042}.get(model_key, 0)
        # Reserve the separate Gemini reasoning rate as well as completion,
        # without assuming cached reads, discounts or a short generation.
        reasoning_rate = rates["completion"] if model_key == "gemini-3.1-flash-lite" else 0
        bound = math.nextafter(((len(request.content) + 4096) * (rates["prompt"] + cache_write)
                                + body["max_tokens"] * (rates["completion"] + reasoning_rate)) / 1e6, math.inf)
        while not self.budget.reserve(bound):
            sleep(.25)
        self.tail += 1
        prefix = self.folder / f"{self.tail:04d}"
        stage = body["response_format"]["json_schema"]["name"]
        receipt_path = prefix.with_name(prefix.name + "-receipt.json")
        charged = 0
        started = monotonic()
        call = ACTIVE_CALL.get()
        attempt_id = uuid4().hex
        reservation = {
            "bound": bound, "hash": digest, "stage": stage, "attempt_id": attempt_id,
            "wire_body_sha256": sha256(request.content).hexdigest(), "wire_body_bytes": len(request.content),
        }
        if call is not None:
            reservation["call_id"] = call["call_id"]
        campaign_fields = {"campaign_id": CAMPAIGN_ID, "invocation": invocation} if CAMPAIGN_ID else {}
        reservation.update(campaign_fields)
        if CAMPAIGN_ID:
            campaign_fields["lifecycle"] = reservation["lifecycle"] = 3
            reservation["conservative_cost"] = MIN_CREDIT_USD > RESERVE
            if retry_round > 1:
                campaign_fields["retry_round"] = reservation["retry_round"] = retry_round
        try:
            with required_write():
                atomic_bytes(prefix.with_name(prefix.name + "-request.json"), request.content)
                write(prefix.with_name(prefix.name + "-reservation.json"), reservation)
                if CAMPAIGN_ID:
                    write(prefix.with_name(prefix.name + "-send.json"),
                          {"attempt_id": attempt_id, "state": "send_started"})
            charged = bound
            try:
                if self.model["model_key"] == "gemini-3.1-flash-lite":
                    response = reference.CachedTransport.handle_request(self, request)
                else:
                    response = httpx.HTTPTransport.handle_request(self, request)
                response.read()
            except httpx.TransportError as error:
                if isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)):
                    charged = 0
                correlation = {"attempt_id": attempt_id} | record_http_attempt(str(receipt_path), status=None, attempt_id=attempt_id)
                write(receipt_path,
                      dict(hash=digest, stage=stage, charged_usd=charged, usage={}, http=None,
                           finish=[], transport_error=type(error).__name__, elapsed_seconds=monotonic() - started,
                           reservation_usd=bound, reported_cost_usd=None,
                           cost_status="unknown" if charged else "not_charged",
                           physical_send_outcome="uncertain" if charged else "connection_failed",
                           **campaign_fields, **correlation))
                raise
            raw_response = response.content
            response_encoding = response.encoding
            use_exact_json = False
            try:
                payload = response.json()
            except ValueError:
                payload = {"non_json": response.text}
            else:
                try:
                    use_exact_json = isinstance(payload, dict) and json.loads(raw_response.decode("utf-8")) == payload
                except ValueError:
                    use_exact_json = False
            if not isinstance(payload, dict):
                payload = {"unexpected_payload": payload}
            usage = completion_usage(payload)
            choices = payload.get("choices") or []
            finish = [item.get("finish_reason") for item in choices if isinstance(item, dict)] if isinstance(choices, list) else []
            original_http = response.status_code
            status, failure = completion_status(
                original_http, payload, body["response_format"]["json_schema"], functional=bool(CAMPAIGN_ID),
            )
            cost, cost_status, charged = recorded_cost(
                status, failure, usage, bound, conservative=reservation.get("conservative_cost", False),
            )
            if failure:
                response = httpx.Response(
                    status, json={"error": {"message": failure}},
                    headers={"retry-after": response.headers.get("retry-after", "")}, request=request,
                )
                if original_http == 200 and failure == "generation_limit":
                    response.extensions["costlink_generation_limit"] = True
            if CAMPAIGN_ID:
                write(prefix.with_name(prefix.name + "-received.json"), {
                    "attempt_id": attempt_id, "state": "response_received", "http": original_http,
                    "received_body_sha256": sha256(raw_response).hexdigest(),
                    "reported_cost_usd": cost,
                    "cost_status": cost_status,
                })
            response_path = prefix.with_name(prefix.name + "-response.json")
            if use_exact_json:
                atomic_bytes(response_path, raw_response)
            else:
                write(response_path, payload)
                atomic_bytes(prefix.with_name(prefix.name + "-response.bin"), raw_response)
            correlation = {"attempt_id": attempt_id} | record_http_attempt(
                str(receipt_path), status=status, response_id=payload.get("id"), attempt_id=attempt_id
            )
            write(receipt_path,
                  dict(hash=digest, stage=stage, charged_usd=charged, usage=usage, http=status,
                       original_http=original_http, reported_cost_usd=cost,
                       reservation_usd=bound, cost_status=cost_status, physical_send_outcome="response_persisted",
                       wire_body_sha256=reservation["wire_body_sha256"], wire_body_bytes=reservation["wire_body_bytes"],
                       received_body_sha256=sha256(raw_response).hexdigest(), exact_response_json=use_exact_json,
                       response_encoding=response_encoding,
                       finish=finish,
                       failure=failure,
                       provider=payload.get("provider"), response_model=payload.get("model"),
                       response_id=payload.get("id"), elapsed_seconds=monotonic() - started, **campaign_fields, **correlation))
            if charged > bound and CAMPAIGN_ID:
                stop("saldo")
            if correlation:
                response.extensions["costlink_attempt_id"] = correlation["attempt_id"]
            if self.reuse_identical and status == 200 and reusable_response(payload, body):
                self.replay.setdefault(digest, []).append(response_path)
            if FULL_OPERATION and provider_denied(status, original_http, failure):
                remember_provider_block(self.folder, invocation)
            elif status in (401, 402, 403, 404):
                stop("saldo" if status == 402 else f"http_{status}")
            return response
        except (OSError, ValueError, TypeError, OverflowError) as error:
            if CAMPAIGN_ID and not isinstance(error, (httpx.TransportError, UnsafeResume)):
                stop("armazenamento")
            raise
        finally:
            self.budget.settle(bound, charged)

    def handle_request(self, request):
        retry_generation_limit = GENERATION_RETRY
        body = request_body(request, self.model)
        digest = sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        while not NEW_CAMPAIGN and self.replay.get(digest):
            path = self.replay[digest][0] if self.reuse_identical else self.replay[digest].pop(0)
            payload = read(path)
            if not reusable_response(payload, body):
                if self.reuse_identical:
                    self.replay[digest].pop(0)
                continue
            # Reuse is recorded apart from paid attempts and adds no reservation.
            receipt_path = path.with_name(path.name.replace("-response", "-receipt"))
            correlation = record_http_attempt(str(receipt_path), status=200, response_id=payload.get("id"), reused=True)
            with (self.folder / "reuses.jsonl").open("a") as log:
                log.write(json.dumps(dict(hash=digest, response=path.name, **correlation)) + "\n")
            replayed = httpx.Response(200, json=payload)
            if correlation:
                replayed.extensions["costlink_attempt_id"] = correlation["attempt_id"]
            mark_returned_http_attempt(replayed)
            return replayed
        headers = {name: value for name, value in request.headers.items() if name != "content-length"}
        wire = httpx.Request(request.method, request.url, headers=headers, json=body, extensions=request.extensions)
        invocation = None
        prior_attempts = 0
        if CAMPAIGN_ID:
            active = ACTIVE_CALL.get()
            if active is None:
                stop("integridade")
                raise UnsafeResume("Chamada sem vínculo com uma etapa instrumentada")
            scope = recovery_scope(body["response_format"]["json_schema"]["name"], AUDIT_SCOPE.get() or {})
            if not hasattr(self, "invocations"):
                self.invocations = Counter()
            key = json.dumps(scope, sort_keys=True, ensure_ascii=False)
            self.invocations[key] += 1
            invocation = scope + [self.invocations[key]]
            try:
                recovered, prior_attempts = recover_response(
                    self.folder, CAMPAIGN_ID, invocation, sha256(wire.content).hexdigest(),
                    lambda payload: reusable_response(payload, body), RETRY_STATUS,
                    retry_generation_limit=retry_generation_limit,
                    **recovery_policy(),
                )
            except UnsafeResume:
                stop("integridade")
                raise
            if recovered is not None:
                path, receipt, replayed = recovered
                record_http_attempt(str(path), status=200, response_id=receipt.get("response_id"), reused=True,
                                    attempt_id=receipt["attempt_id"], source_call_id=receipt["call_id"])
                with required_write(), (self.folder / "reuses.jsonl").open("a", encoding="utf-8") as log:
                    log.write(json.dumps({"response": path.name, "attempt_id": receipt["attempt_id"],
                                          "source_call_id": receipt["call_id"], "call_id": active["call_id"],
                                          "campaign_id": CAMPAIGN_ID, "invocation": invocation,
                                          "reason": "retomada_da_mesma_chamada"}) + "\n")
                    sync_file(log)
                replayed.extensions["costlink_attempt_id"] = receipt["attempt_id"]
                mark_returned_http_attempt(replayed)
                return replayed
        delays = (0, 15, 30, 60)
        retry_round = 1
        if GENERATION_RETRY:
            completed_rounds, prior_attempts = divmod(prior_attempts, ATTEMPTS_PER_ROUND)
            retry_round += completed_rounds
        if prior_attempts >= len(delays):
            raise UnsafeResume("Limite de tentativas da chamada já atingido")
        wait_hint = 0
        for attempt in range(prior_attempts, len(delays)):
            delay = delays[attempt]
            if delay:
                started = monotonic()
                sleep(max(delay, wait_hint))
                evidence = RETRIEVAL_AUDIT.get()
                if evidence is not None:
                    evidence.emit("llm_retry_wait", attempt=attempt + 1, duration_seconds=monotonic() - started)
            if reference.STOP.is_set():
                raise RuntimeError("Campanha interrompida")
            if CAMPAIGN_ID and attempt > prior_attempts:
                try:
                    reconcile_attempts(self.folder, CAMPAIGN_ID, **recovery_policy())
                except UnsafeResume:
                    stop("integridade")
                    raise
            try:
                if retry_round > 1:
                    response = self.send_recorded(wire, body, digest, invocation, retry_round=retry_round)
                elif CAMPAIGN_ID:
                    response = self.send_recorded(wire, body, digest, invocation)
                else:
                    response = self.send_recorded(wire, body, digest)
            except httpx.TransportError as error:
                safe_connection_failure = isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout))
                recorded_transport_loss = isinstance(error, (httpx.ReadError, httpx.ReadTimeout, httpx.WriteError,
                                                             httpx.WriteTimeout, httpx.RemoteProtocolError, httpx.CloseError))
                if CAMPAIGN_ID and not (safe_connection_failure or (FULL_OPERATION and recorded_transport_loss)):
                    stop("integridade")
                    raise
                if attempt == 3:
                    raise
                continue
            if (response.status_code not in RETRY_STATUS
                    and not (retry_generation_limit and response.status_code == 422
                             and response.extensions.get("costlink_generation_limit") is True)):
                mark_returned_http_attempt(response)
                return response
            header = response.headers.get("retry-after", "")
            wait_hint = min(120, int(header)) if header.isdecimal() else 0
        mark_returned_http_attempt(response)
        return response


def configure(slug, model, settings):
    reference.MODEL = model["model_key"]
    native = reference.models.MODELS[reference.MODEL]
    assert native["model"] == model["model"] and native["provider"] == "openrouter"
    native.update(reasoning=model["reasoning"], max_output_tokens=model["max_tokens"])
    if "service_tier" in model:
        native["service_tier"] = model["service_tier"]
    reference.WORK = WORK / slug
    reference.PROJECT = PROJECT
    reference.CLASSES = settings["classes"]
    reference.K = settings["k"]
    reference.RETRIEVAL_AUDIT_DIR = WORK / "retrieval-audit"
    reference.chain.RETRIEVAL_AUDIT_DIR = reference.RETRIEVAL_AUDIT_DIR
    reference.baseline.RETRIEVAL_AUDIT_DIR = reference.RETRIEVAL_AUDIT_DIR
    reference.EXPERIMENTS = {arm: {k: f"independente-{arm}-k{k}" for k in reference.K}
                             for arm in settings["metodos"]}
    for method, native in (("chain-kg", reference.chain), ("baseline", reference.baseline)):
        native.RESULTS_DIR = reference.WORK / method / "results"
        native.TRACES_DIR = reference.WORK / method / "traces"


def create_plans(rows, slug, model, settings, graph):
    configure(slug, model, settings)
    stamp = dict(registro_sha256=digest_file(REGISTER), modelo=model, acervo=PROJECT,
                 sinapi_classes=settings["classes"], disambiguation_top_k=1,
                 code_sha256={
                     "chain_kg": code_fingerprint(reference.chain.__file__, "chain_kg"),
                     "baseline": code_fingerprint(reference.baseline.__file__, "semantic_baseline"),
                 })
    if CAMPAIGN_ID:
        frozen = read(WORK / "configuracao-nova.json")
        stamp.update(campaign_id=CAMPAIGN_ID, model_slug=slug,
                     registro_sha256=frozen["inputs"]["avaliacao/REGISTRO-AVALIACAO-INDEPENDENTE.json"])
    manifest_path = reference.WORK / "setup.json"
    if manifest_path.exists() and read(manifest_path) != stamp:
        raise ValueError(f"Configuração alterada em {manifest_path}")
    if not manifest_path.exists():
        write(manifest_path, stamp)
    chunks = [row["chunk"] for row in rows]
    golds = {row["chunk"]["chunk_id"]: row["gold"] for row in rows}
    plans = {}
    for arm, variants in reference.EXPERIMENTS.items():
        native = reference.chain if arm == "chain-kg" else reference.baseline
        plans[arm] = {k: native.save_plan(
            native.RESULTS_DIR / native.get_experiment_folder(reference.MODEL, variant, PROJECT),
            chunks, golds, dict(stamp, arm=arm, candidate_k=k), 1, True)
            for k, variant in variants.items()}
    assert sum(len(plan) for variants in plans.values() for plan in variants.values()) == len(rows) * 20
    return rows, graph, plans


def resume_result(path, identifier, plan):
    return current_result(path, identifier, plan, verify_evidence=not FULL_OPERATION)


def skip_provider_blocks(is_completed):
    def check(model, identifier, experiment=None, project=None, *, planned_input=None):
        return provider_blocked(identifier, planned_input) or is_completed(
            model, identifier, experiment, project, planned_input=planned_input,
        )
    return check


def observe(batch, plans, *, evidence_out=None, expected_folders=None):
    counts = Counter()
    for arm, variants in reference.EXPERIMENTS.items():
        native = reference.chain if arm == "chain-kg" else reference.baseline
        for k, variant in variants.items():
            for row in batch:
                ident = row["chunk"]["chunk_id"]
                path = native.get_result_path(reference.MODEL, ident, variant, PROJECT)
                evidence = {} if evidence_out is not None else None
                plan = plans[arm][k][ident]
                result = (resume_result(path, ident, plan) if evidence is None
                          else current_result(path, ident, plan, evidence_out=evidence))
                if expected_folders is not None:
                    expected_folders.add(path.parent)
                if (not result or result["status"] != "success") and provider_blocked(ident, plan):
                    counts["provider_blocked"] += 1
                    continue
                if result:
                    if evidence_out is not None:
                        for attempt, relative in evidence["attempts"].items():
                            if evidence_out.setdefault(attempt, relative) != relative:
                                counts["invalid_evidence"] += 1
                                break
                        else:
                            counts[result["status"]] += 1
                    else:
                        counts[result["status"]] += 1
                elif CAMPAIGN_ID and path.exists() and (read_result(path) or {}).get("status") != "error":
                    counts["invalid_evidence"] += 1
                else:
                    counts["missing"] += 1
    return counts


def try_with_local_retry(call):
    for delay in (1, 3, 9, None):
        try:
            return call()
        except (httpx.TransportError, RequestsConnectionError, RequestsTimeout):
            if delay is None:
                raise
            sleep(delay)
        except httpx.HTTPStatusError as error:
            if delay is None or error.response.status_code not in RETRY_STATUS:
                raise
            sleep(delay)


def current_capacity():
    return read_result(WORK / NANO_CAPACITY_RECORD) or read_result(WORK / MODEL_CAPACITY_RECORD)


def batch_layout(slug):
    if capacity := current_capacity():
        return capacity["legacy_until"][slug], capacity["batch_sizes"][slug]
    record = read_result(WORK / PARALLELISM_RECORD)
    if record is None:
        return 0, FULL_OPERATION["batch_sizes"][slug] if FULL_OPERATION else 16
    legacy_until = record["qwen_legacy_until"] if slug == "qwen" else 0
    return legacy_until, record["batch_sizes"][slug]


def run_batch(slug, start, settings, plans_by_model, workers, budget):
    model = settings["modelos"][slug]
    configure(slug, model, settings)
    registered_plan = plans_by_model[slug]
    rows, _, plans = registered_plan
    legacy_until, batch_size = batch_layout(slug)
    end = min(start + (16 if start < legacy_until else batch_size), len(rows))
    batch = rows[start:end]
    expected = len(batch) * 20
    counts = observe(batch, plans)
    if counts["success"] + counts["provider_blocked"] == expected:
        return True
    if counts["invalid_evidence"]:
        stop("integridade")
        return False

    opts = SimpleNamespace(pilot=False, start=start, end=end, workers=workers,
                           arms=list(reference.EXPERIMENTS), cap=0)
    for _ in range(1 if NEW_CAMPAIGN else 2):
        if reference.STOP.is_set():
            break
        try:
            with (patch.object(decision_audit, "CAMPAIGN_PROMPT_PROFILE", FROZEN_DIAGNOSTIC_PROFILE),
                  patch.object(reference, "Capture", type("ModelTransport", (Transport,), {"model": model})),
                  patch.object(reference, "Budget", lambda _: budget),
                  patch.object(reference, "load_plan", lambda: registered_plan),
                  patch.object(reference, "retrieve", retrieve_with_retry),
                  patch.object(reference.chain, "current_result", resume_result),
                  patch.object(reference.baseline, "current_result", resume_result),
                  patch.object(reference.chain, "is_completed", skip_provider_blocks(reference.chain.is_completed)),
                  patch.object(reference.baseline, "is_completed", skip_provider_blocks(reference.baseline.is_completed)),
                  patch.object(reference.chain, "save_report", lambda *args: None),
                  patch.object(reference.baseline, "save_report", lambda *args: None)):
                reference.main(opts)
        except (httpx.TransportError, RequestsConnectionError, RequestsTimeout) as error:
            print(f"Falha de transporte em {slug} {start+1}-{end}: {type(error).__name__}", flush=True)
        except ResponseHandlingException as error:
            if not isinstance(error.source, httpx.TransportError):
                raise
            print(f"Falha de conexão com Qdrant em {slug} {start+1}-{end}", flush=True)
        counts = observe(batch, plans)
        checkpoint = reference.WORK / "lotes" / f"{start+1:03d}-{end:03d}.json"
        write(checkpoint, dict(modelo=slug, inicio=start + 1, fim=end, contagens=dict(counts)))
        print(f"LOTE {slug} {start+1}-{end} {dict(counts)} USD {budget.spent:.5f}", flush=True)
        if counts["success"] + counts["provider_blocked"] == expected:
            return True
        if counts["invalid_evidence"]:
            stop("integridade")
            return False
    return False


def record_launch(started_spend, credit, workers, parallel_models):
    launch = WORK / "lancamentos.json"
    launches = read(launch) if launch.exists() else []
    entry = dict(registro_sha256=digest_file(REGISTER), executor_sha256=digest_file(Path(__file__)),
                 saldo_usd=credit, reserva_usd=MIN_CREDIT_USD, registrado_antes_usd=started_spend,
                 workers=workers, modelos_em_paralelo=parallel_models, fila_por_modelo=parallel_models)
    if capacity := current_capacity():
        entry.update(batch_sizes=capacity["batch_sizes"], model_workers=capacity["model_workers"],
                     legacy_until=capacity["legacy_until"])
    elif operational := read_result(WORK / PARALLELISM_RECORD):
        entry.update(batch_sizes=operational["batch_sizes"], qwen_legacy_until=operational["qwen_legacy_until"])
    elif FULL_OPERATION:
        entry.update(FULL_OPERATION)
    launches.append(entry)
    write(launch, launches)
    print(f"Saldo OpenRouter US$ {credit:.6f}, reserva US$ {MIN_CREDIT_USD:.2f}", flush=True)


def run_campaign(rows, graph, settings, plans_by_model, workers):
    budget = Budget()
    started_spend = budget.spent
    credit = try_with_local_retry(available_credit)
    if not math.isfinite(credit):
        raise ValueError("Crédito disponível não pôde ser confirmado")
    record_launch(started_spend, credit, workers, False)
    if credit <= MIN_CREDIT_USD:
        stop("saldo")
        return
    authorized_cap = started_spend + credit - MIN_CREDIT_USD
    if AUTHORIZED_USD is not None:
        authorized_cap = min(authorized_cap, AUTHORIZED_USD)
    starts = range(0, len(rows), 16)
    pending = [(slug, start) for start in starts for slug in settings["modelos"]]
    while pending:
        remaining = []
        for slug, start in pending:
            if reference.STOP.is_set():
                return
            configure(slug, settings["modelos"][slug], settings)
            batch = rows[start:start + 16]
            if observe(batch, plans_by_model[slug][2])["success"] == len(batch) * 20:
                continue
            recent_credit = try_with_local_retry(available_credit)
            budget.cap = max(budget.spent, min(authorized_cap, budget.spent + recent_credit - MIN_CREDIT_USD))
            if budget.cap <= budget.spent:
                stop("saldo")
                return
            if not run_batch(slug, start, settings, plans_by_model, workers, budget):
                remaining.append((slug, start))
        pending = remaining if GENERATION_RETRY or not NEW_CAMPAIGN else []
        if pending and not reference.STOP.is_set():
            print(f"Nova tentativa para {len(pending)} lotes pendentes em 60 s.", flush=True)
            sleep(60)


def parallel_worker_start(work, budget, settings, plans, new_campaign, endpoint, collection,
                          campaign_id, min_free_bytes, diagnostic_profile=None, full_operation=None, storage_volume=None,
                          provider_blocks=(), storage_volume_min_free_bytes=None):
    global WORK, PARALLEL_BUDGET, PARALLEL_SETTINGS, PARALLEL_PLANS, NEW_CAMPAIGN, CAMPAIGN_ID, MIN_FREE_BYTES, MIN_CREDIT_USD
    global GENERATION_RETRY
    global FROZEN_DIAGNOSTIC_PROFILE, FULL_OPERATION, STORAGE_VOLUME, STORAGE_VOLUME_MIN_FREE_BYTES
    CAMPAIGN_ID = campaign_id
    FROZEN_DIAGNOSTIC_PROFILE = diagnostic_profile
    FULL_OPERATION = full_operation
    PROVIDER_BLOCKS.update(provider_blocks)
    STORAGE_VOLUME = storage_volume
    STORAGE_VOLUME_MIN_FREE_BYTES = storage_volume_min_free_bytes
    GENERATION_RETRY = bool(campaign_id and ((work / GENERATION_RETRY_RECORD).is_file()
                                           or (full_operation or {}).get("retry_generation_rounds")))
    MIN_FREE_BYTES = min_free_bytes
    WORK = work
    scope = read_result(WORK / "escopo-atual.json")
    MIN_CREDIT_USD = scope["minimum_credit_usd"] if scope else RESERVE
    PARALLEL_BUDGET = budget
    PARALLEL_SETTINGS = settings
    PARALLEL_PLANS = plans
    NEW_CAMPAIGN = new_campaign
    reference.ENDPOINT = endpoint
    reference.baseline.DEFAULT_COLLECTION = collection
    reference.STOP = budget.event
    guard_persistence()


def parallel_model(slug, pending, workers):
    budget = PARALLEL_BUDGET
    while pending and not budget.event.is_set():
        remaining = []
        for start in pending:
            if budget.event.is_set():
                return
            if not run_batch(slug, start, PARALLEL_SETTINGS, PARALLEL_PLANS, workers, budget):
                remaining.append(start)
        pending = remaining if GENERATION_RETRY or not NEW_CAMPAIGN else []
        if pending and not budget.event.is_set():
            print(f"Nova tentativa para {len(pending)} lotes de {slug} em 60 s.", flush=True)
            budget.event.wait(60)


def confirmed_credit():
    account = try_with_local_retry(credit_account)
    funded, used = account["total_credits"], account["total_usage"]
    if not all(math.isfinite(amount) and amount >= 0 for amount in (funded, used)):
        raise ValueError("Crédito disponível não pôde ser confirmado")
    return funded, funded - used


def refreshed_cap(previous_cap, previous_funded, funded, credit, observed_spend):
    # Only a confirmed change in total funding can increase admission. A lagging
    # usage counter cannot replenish the amount already counted locally.
    return min(previous_cap + (funded - previous_funded), observed_spend + credit - MIN_CREDIT_USD)


def run_parallel(rows, settings, plans_by_model, workers):
    started_spend = Budget().spent
    refresh_credit = bool(FULL_OPERATION)
    if refresh_credit:
        funded, credit = confirmed_credit()
    else:
        credit = try_with_local_retry(available_credit)
    if not math.isfinite(credit):
        raise ValueError("Crédito disponível não pôde ser confirmado")
    record_launch(started_spend, credit, workers, True)
    if credit <= MIN_CREDIT_USD:
        stop("saldo")
        return

    pending = {}
    for slug, model in settings["modelos"].items():
        configure(slug, model, settings)
        unfinished = []
        legacy_until, batch_size = batch_layout(slug)
        starts = [*range(0, legacy_until, 16), *range(legacy_until, len(rows), batch_size)]
        for start in starts:
            batch = rows[start:start + (16 if start < legacy_until else batch_size)]
            counts = observe(batch, plans_by_model[slug][2])
            if counts.get("success", 0) + counts.get("provider_blocked", 0) != len(batch) * 20:
                unfinished.append(start)
        if unfinished:
            pending[slug] = unfinished
    if not pending:
        return

    capacity = current_capacity() or FULL_OPERATION
    model_workers = capacity["model_workers"] if capacity else dict.fromkeys(pending, workers)
    context = multiprocessing.get_context("spawn")
    funded_cap = started_spend + credit - MIN_CREDIT_USD
    cap = funded_cap
    if AUTHORIZED_USD is not None:
        cap = min(cap, AUTHORIZED_USD)
    budget = SharedBudget(context, started_spend, cap, refresh_credit=refresh_credit)
    with ProcessPoolExecutor(max_workers=len(pending), mp_context=context,
                             initializer=parallel_worker_start,
                             initargs=(WORK, budget, settings, plans_by_model, NEW_CAMPAIGN,
                                       reference.ENDPOINT, reference.baseline.DEFAULT_COLLECTION,
                                       CAMPAIGN_ID, MIN_FREE_BYTES, FROZEN_DIAGNOSTIC_PROFILE,
                                       FULL_OPERATION, STORAGE_VOLUME, PROVIDER_BLOCKS,
                                       STORAGE_VOLUME_MIN_FREE_BYTES)) as pool:
        try:
            running = {pool.submit(parallel_model, slug, batches, model_workers[slug])
                       for slug, batches in pending.items()}
            next_credit_check = monotonic() + 30
            while running:
                done, running = wait(running, timeout=.25 if refresh_credit else 30, return_when=FIRST_COMPLETED)
                for future in done:
                    future.result()
                if not running or budget.event.is_set():
                    continue
                observed_spend = budget.spent
                if refresh_credit:
                    if not budget.refresh_requested.is_set() and monotonic() < next_credit_check:
                        continue
                    latest_funded, recent_credit = confirmed_credit()
                    funded_cap = refreshed_cap(funded_cap, funded, latest_funded, recent_credit, observed_spend)
                    funded = latest_funded
                    if recent_credit <= MIN_CREDIT_USD:
                        budget.record_stop("saldo")
                    else:
                        budget.apply_credit(min(funded_cap, AUTHORIZED_USD) if AUTHORIZED_USD is not None else funded_cap)
                    next_credit_check = monotonic() + 30
                else:
                    recent_credit = try_with_local_retry(available_credit)
                    if not math.isfinite(recent_credit) or recent_credit <= MIN_CREDIT_USD:
                        budget.record_stop("saldo")
                    else:
                        budget.tighten(observed_spend + recent_credit - MIN_CREDIT_USD)
        except BaseException:
            budget.event.set()
            raise
    if budget.reason.value:
        stop(STOP_REASONS[budget.reason.value])


def finalize(rows, settings, plans_by_model):
    integrity_error = None
    try:
        spent = Budget().spent
    except UnsafeResume as error:
        spent = None
        integrity_error = str(error)
    results = {}
    attempts = {} if CAMPAIGN_ID and not FULL_OPERATION else None
    expected_folders = set() if attempts is not None else None
    for slug, model in settings["modelos"].items():
        configure(slug, model, settings)
        counts = observe(rows, plans_by_model[slug][2], evidence_out=attempts, expected_folders=expected_folders)
        results[slug] = dict(counts)
    assert sum(sum(counts.values()) for counts in results.values()) == settings["registros_planejados"]
    complete = integrity_error is None and all(counts.get("success", 0) == len(rows) * 20 for counts in results.values())
    if complete and CAMPAIGN_ID:
        try:
            if FULL_OPERATION:
                attempts = {}
                expected_folders = set()
                for slug, model in settings["modelos"].items():
                    configure(slug, model, settings)
                    results[slug] = dict(observe(rows, plans_by_model[slug][2], evidence_out=attempts,
                                                 expected_folders=expected_folders))
                if any(counts.get("success", 0) != len(rows) * 20 for counts in results.values()):
                    raise ValueError("Resultados com evidências a conferir na apuração final")
            frozen = read(WORK / "configuracao-nova.json")
            ids = set(frozen["corpus"]["service_ids"])
            actual_folders = {p.parent for p in WORK.glob("*/*/results/*/*.json")}
            if actual_folders != expected_folders or len(actual_folders) != len(frozen["conditions"]):
                raise ValueError("Condições ausentes ou excedentes")
            for folder in expected_folders:
                actual = {p.stem for p in folder.glob("*.json")} - {"manifest", "report", "analysis_report"}
                if actual != ids:
                    raise ValueError(f"Serviços ausentes ou excedentes em {folder.name}")
            for _ in receipt_inventory(WORK, CAMPAIGN_ID, attempts, **recovery_policy()):
                pass
        except (ValueError, OSError, KeyError) as error:
            integrity_error = str(error)
            complete = False
    state = dict(completa=complete, parada=STOP_REASON, resultados=results, custo_contabilizado_usd=spent)
    if CAMPAIGN_ID:
        state.update(campaign_id=CAMPAIGN_ID, erro_integridade=integrity_error)
    write(WORK / "estado.json", state)
    print(json.dumps(state, ensure_ascii=False), flush=True)


def bind_scope(args, frozen, rows):
    """Persist a launch scope once, within the exclusive campaign lock."""
    identifiers = {row["chunk"]["chunk_id"] for row in rows}
    selected = {entry["service_id"] for entry in frozen["controlled_batch_proposal"]} if args.controlled_batch else identifiers
    if args.controlled_batch and (selected != PILOT_SERVICES or not selected <= identifiers):
        raise ValueError("Serviços do piloto divergem do delineamento autorizado")
    if not args.controlled_batch and not args.full_campaign:
        raise ValueError("Escolha explicitamente o escopo da execução")
    selected_rows = [row for row in rows if row["chunk"]["chunk_id"] in selected]
    path = WORK / "escopo-atual.json"
    stamp = {
        "campaign_id": frozen["campaign_id"],
        "frozen_sha256": digest_file(WORK / "configuracao-nova.json"),
        "controlled_batch": args.controlled_batch, "service_ids": sorted(selected),
        "conditions": 80, "planned_results": len(selected_rows) * 80,
        "budget_usd": AUTHORIZED_USD, "minimum_free_bytes": MIN_FREE_BYTES,
        "minimum_credit_usd": MIN_CREDIT_USD, "parallel_models": args.parallel_models,
        "workers_per_model": args.workers,
    }
    if FULL_OPERATION:
        stamp["full_campaign_operation"] = FULL_OPERATION
    if STORAGE_VOLUME is not None:
        stamp["storage_volume"] = str(STORAGE_VOLUME)
    if path.exists():
        if operational := read_result(WORK / PARALLELISM_RECORD):
            if (not args.full_campaign or not args.parallel_models
                    or args.workers != operational["workers_per_model"]):
                raise ValueError("Paralelismo diferente da revisão autorizada")
            # Compare the unchanged base scope. The worker override is pinned separately.
            stamp["workers_per_model"] = 1
        if read_result(path) != stamp:
            raise ValueError("Escopo autorizado ou limites operacionais divergentes")
    else:
        if any(WORK.glob("*/http/*")) or any(WORK.glob("*/lotes/*")):
            raise ValueError("Escopo autorizado ausente em diretório com execução anterior")
        write(path, stamp)
    return selected_rows


def main():
    global WORK, NEW_CAMPAIGN, CAMPAIGN_ID, AUTHORIZED_USD, MIN_FREE_BYTES, MIN_CREDIT_USD
    global GENERATION_RETRY
    global FROZEN_DIAGNOSTIC_PROFILE, FULL_OPERATION, STORAGE_VOLUME, STORAGE_VOLUME_MIN_FREE_BYTES
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--workers", type=int, default=10, help="Trabalhadores por modelo")
    parser.add_argument("--parallel-models", action="store_true")
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--new-campaign", action="store_true")
    parser.add_argument("--graphdb-endpoint")
    parser.add_argument("--collection")
    parser.add_argument("--kg-path", type=Path)
    parser.add_argument("--definitive-fixture", type=Path)
    parser.add_argument("--budget-usd", type=float)
    parser.add_argument("--enable-credit-refresh", action="store_true",
                        help="Registra a revisão de recarga no congelamento existente da campanha integral")
    parser.add_argument("--enable-lost-response-retry", action="store_true",
                        help="Registra a revisão de retentativas de transporte na campanha integral")
    parser.add_argument("--enable-provider-block", action="store_true",
                        help="Registra a revisão de isolamento do bloqueio do provedor")
    parser.add_argument("--enable-balance-retry", action="store_true",
                        help="Registra a revisão de retentativa após recusa por saldo")
    parser.add_argument("--enable-storage-margin", action="store_true",
                        help="Registra a margem operacional revisada do volume C:")
    parser.add_argument("--min-free-gib", type=float)
    parser.add_argument("--storage-volume", type=Path, help="Volume montado adicional sujeito à mesma margem livre")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--controlled-batch", action="store_true")
    scope.add_argument("--full-campaign", action="store_true")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers deve ser positivo")
    if (args.enable_credit_refresh or args.enable_lost_response_retry or args.enable_provider_block
            or args.enable_balance_retry or args.enable_storage_margin) and not (
            args.new_campaign and args.full_campaign and args.parallel_models):
        parser.error("A revisão requer retomada explícita da campanha integral em paralelo")
    revised = read(REGISTER)["estado"] == "configuracao_congelada_acervo_revisado"
    NEW_CAMPAIGN = args.new_campaign
    FROZEN_DIAGNOSTIC_PROFILE = None
    FULL_OPERATION = None
    STORAGE_VOLUME = args.storage_volume.resolve() if args.storage_volume else None
    STORAGE_VOLUME_MIN_FREE_BYTES = None
    if NEW_CAMPAIGN:
        if not args.work_dir or not args.definitive_fixture:
            parser.error("--new-campaign requer --work-dir e --definitive-fixture")
        if args.controlled_batch:
            if not args.parallel_models:
                parser.error("O piloto requer o controle compartilhado de --parallel-models")
            MIN_CREDIT_USD = 1.10
        if not args.preflight or args.controlled_batch or args.full_campaign:
            for name, value in (("--budget-usd", args.budget_usd), ("--min-free-gib", args.min_free_gib)):
                if value is None or not math.isfinite(value) or value <= 0:
                    parser.error(f"Execução requer {name} positivo e aprovado.")
            if args.controlled_batch and args.budget_usd > 2:
                parser.error("O teto acumulado autorizado para o piloto é de US$ 2,00")
            AUTHORIZED_USD = args.budget_usd
            MIN_FREE_BYTES = int(args.min_free_gib * 1024**3)
    elif any((args.graphdb_endpoint, args.collection, args.kg_path, args.definitive_fixture,
              args.budget_usd is not None, args.min_free_gib is not None, STORAGE_VOLUME is not None,
              args.controlled_batch, args.full_campaign)):
        parser.error("A seleção de artefatos ou limites requer --new-campaign")
    WORK = (args.work_dir or (WORK / "revisada" if revised else WORK)).resolve()
    WORK.mkdir(parents=True, exist_ok=True)
    with (WORK / "campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        frozen = None
        scope_path = WORK / "escopo-atual.json"
        if scope_path.exists() and (not NEW_CAMPAIGN or not (args.controlled_batch or args.full_campaign)
                                     or bool((read_result(scope_path) or {}).get("controlled_batch")) != args.controlled_batch):
            raise ValueError("Escopo existente exige retomada explícita com o mesmo modo")
        if NEW_CAMPAIGN and not args.preflight and not (args.controlled_batch or args.full_campaign):
            raise ValueError("Escolha explicitamente o escopo da execução")
        if NEW_CAMPAIGN:
            revision_options = {"enable_credit_refresh": True} if args.enable_credit_refresh else {}
            if args.enable_lost_response_retry:
                revision_options["enable_lost_response_retry"] = True
            if args.enable_provider_block:
                revision_options["enable_provider_block"] = True
            if args.enable_balance_retry:
                revision_options["enable_balance_retry"] = True
            if args.enable_storage_margin:
                revision_options["enable_storage_margin"] = True
            receipt, rows, graph, frozen = try_with_local_retry(lambda: freeze_new_campaign(
                args.definitive_fixture.resolve(), args.kg_path, args.graphdb_endpoint, args.collection,
                **revision_options,
            ))
            CAMPAIGN_ID = frozen["campaign_id"]
            FROZEN_DIAGNOSTIC_PROFILE = frozen["diagnostic_profile"]
            FULL_OPERATION = frozen.get("full_campaign_operation") if args.full_campaign else None
            if (WORK / STORAGE_MARGIN_RECORD).is_file():
                margin = read(WORK / STORAGE_MARGIN_RECORD)
                if not FULL_OPERATION or str(STORAGE_VOLUME) != margin["storage_volume"]:
                    raise ValueError("A revisão de disco diverge do volume autorizado para a campanha integral")
                STORAGE_VOLUME_MIN_FREE_BYTES = margin["minimum_free_bytes"]
            if FULL_OPERATION and not args.parallel_models:
                parser.error("A campanha integral congelada requer --parallel-models")
            GENERATION_RETRY = ((WORK / GENERATION_RETRY_RECORD).is_file()
                                or bool((FULL_OPERATION or {}).get("retry_generation_rounds")))
            guard_persistence()
        else:
            receipt, rows, graph = try_with_local_retry(load_registered)
        validate_service_inputs(rows, frozen["inputs"]["avaliacao/REGISTRO-AVALIACAO-INDEPENDENTE.json"] if frozen else None)
        selected_rows = bind_scope(args, frozen, rows) if frozen and (args.controlled_batch or args.full_campaign) else rows
        settings = receipt["configuracao"]
        assert settings["desambiguacao"] == {"modo": "llm", "max_codigos": 1}
        assert all(value is None for value in settings["tetos_intermediarios"].values())
        assert settings["api"] == "OpenRouter"
        plans = {slug: create_plans(rows, slug, model, settings, graph) for slug, model in settings["modelos"].items()}
        print(f"Pré-checagem: {len(rows)} serviços e {settings['condicoes']} condições", flush=True)
        if args.preflight:
            return
        if revised and not NEW_CAMPAIGN:
            transfer = read(WORK / "reaproveitamento.json")
            assert transfer["registro_atual_sha256"] == digest_file(REGISTER)
            assert transfer["resultados_reaproveitados"] == 220
        if NEW_CAMPAIGN:
            if not storage_available():
                raise RuntimeError("Espaço livre inferior à margem aprovada")
            plans = {slug: (selected_rows, prefix_graph, plan)
                     for slug, (_, prefix_graph, plan) in plans.items()}
        try:
            if args.parallel_models:
                run_parallel(selected_rows, settings, plans, args.workers)
            else:
                run_campaign(selected_rows, graph, settings, plans, args.workers)
        finally:
            finalize(rows, settings, plans)


if __name__ == "__main__":
    main()
