"""Recover exact responses from a prior attempt of the same logical invocation."""
from hashlib import sha256
import json
from pathlib import Path

import httpx

from evaluation_kg.benchmark_artifacts import atomic_json, read_result


class UnsafeResume(ValueError):
    pass


ATTEMPTS_PER_ROUND = 4
RETRY_STATUS = frozenset({408, 429, 500, 502, 503, 504})


def retryable_failure(receipt, retry_status, retry_generation_limit, *, retry_uncertain=False,
                      retry_balance_denial=False):
    return (receipt.get("http") in retry_status or receipt["physical_send_outcome"] == "connection_failed"
            or (retry_uncertain and receipt["physical_send_outcome"] == "uncertain")
            or (retry_balance_denial and receipt.get("http") == 402 and receipt.get("original_http") == 402
                and receipt["physical_send_outcome"] == "response_persisted"
                and receipt.get("cost_status") == "not_charged" and receipt.get("charged_usd") == 0)
            or (retry_generation_limit and receipt["physical_send_outcome"] == "response_persisted"
                and receipt.get("original_http") == 200 and receipt.get("http") == 422
                and receipt.get("failure") == "generation_limit"))


def recovery_scope(stage, scope):
    # Branch and journal UUIDs are assigned again after interruption.
    return [stage, *[scope.get(field) for field in (
        "method", "k", "classes", "group_id", "caderno", "normalized_component",
    )]]


def read_attempt(path, reservation, *, retry_uncertain=False):
    receipt_path = path.with_name(path.name.replace("-reservation", "-receipt"))
    receipt = read_result(receipt_path)
    if receipt is None and not receipt_path.exists() and reservation.get("lifecycle") in (2, 3):
        send = path.with_name(path.name.replace("-reservation", "-send"))
        received = path.with_name(path.name.replace("-reservation", "-received"))
        prefix = path.name.removesuffix("-reservation.json")
        if not any(item.exists() for item in (send, received, path.with_name(prefix + "-response.json"),
                                               path.with_name(prefix + "-response.bin"))):
            request = path.with_name(prefix + "-request.json")
            if not request.is_file() or sha256(request.read_bytes()).hexdigest() != reservation["wire_body_sha256"]:
                raise UnsafeResume(f"Requisição anterior ao envio ausente ou divergente: {path.name}")
            receipt = {key: reservation[key] for key in (
                "hash", "stage", "attempt_id", "call_id", "campaign_id", "invocation",
            )} | {
                "lifecycle": reservation["lifecycle"], "physical_send_outcome": "not_started", "http": None,
                "charged_usd": 0, "reported_cost_usd": None, "cost_status": "not_charged",
                "finish": [], "usage": {}, "transport_error": "interrupted_before_send",
            }
            if "retry_round" in reservation:
                receipt["retry_round"] = reservation["retry_round"]
            atomic_json(receipt_path, receipt)
    if receipt is None or (receipt.get("physical_send_outcome") == "uncertain" and not retry_uncertain):
        raise UnsafeResume(f"Tentativa com desfecho incerto: {path.name}")
    return receipt_path, receipt


ATTEMPT_FILES = (
    "-request.json", "-reservation.json", "-send.json", "-received.json",
    "-response.json", "-response.bin", "-receipt.json",
)


def reconcile_attempts(folder, campaign_id, *, recover_not_started=True, retry_uncertain=False,
                       retry_balance_denial=False):
    """Check all evidence in a lane before it is used for spending or resuming."""
    from evaluation_kg.campaign_integrity import verify_attempt

    prefixes = {file.name.removesuffix(suffix) for file in folder.iterdir() for suffix in ATTEMPT_FILES
                if file.name.endswith(suffix)} if folder.exists() else set()
    verified = []
    attempts = {}
    logical_calls = {}
    try:
        for prefix in sorted(prefixes):
            path = folder / (prefix + "-reservation.json")
            reservation = read_result(path)
            if not reservation or reservation.get("campaign_id") != campaign_id:
                raise UnsafeResume(f"Reserva ausente, ilegível ou vinculada a outra campanha: {path.name}")
            if recover_not_started:
                receipt_path, receipt = read_attempt(path, reservation, retry_uncertain=retry_uncertain)
            else:
                receipt_path = folder / (prefix + "-receipt.json")
                receipt = read_result(receipt_path)
                if not receipt or (receipt.get("physical_send_outcome") == "uncertain" and not retry_uncertain):
                    raise UnsafeResume(f"Resultado físico indeterminado: {path.name}")
            key = receipt["attempt_id"]
            if key in attempts:
                raise UnsafeResume(f"Identificador de tentativa duplicado: {path.name}")
            expected = dict(attempt_id=key, status=receipt["http"], response_id=receipt.get("response_id"))
            _, _, payload = verify_attempt(receipt_path, expected, receipt["call_id"], campaign_id)
            logical_key = json.dumps(reservation["invocation"], sort_keys=True)
            previous = logical_calls.setdefault(logical_key, [])
            retry_round = receipt.get("retry_round", 1)
            expected_round, within_round = divmod(len(previous), ATTEMPTS_PER_ROUND)
            if (type(retry_round) is not int or retry_round != reservation.get("retry_round", 1)
                    or retry_round != expected_round + 1):
                raise UnsafeResume("Rodada física incompatível com o histórico da chamada")
            if receipt.get("physical_send_outcome") != "not_started":
                if (any(entry["http"] == 200 and not entry.get("failure") for entry in previous)
                        or any(entry["wire_body_sha256"] != reservation["wire_body_sha256"] for entry in previous)):
                    raise UnsafeResume("Sequência física incompatível com a mesma chamada lógica")
                if (retry_round > 1 and within_round == 0
                        and not all(retryable_failure(entry, RETRY_STATUS, retry_generation_limit=True,
                                                      retry_uncertain=retry_uncertain,
                                                      retry_balance_denial=retry_balance_denial)
                                    for entry in previous[-ATTEMPTS_PER_ROUND:])):
                    raise UnsafeResume("Rodada posterior a uma falha fora da política de retentativa")
                previous.append(receipt | {"wire_body_sha256": reservation["wire_body_sha256"]})
            attempts[key] = (receipt_path.name, receipt)
            verified.append((receipt_path, receipt, reservation, payload))
        reuses = folder / "reuses.jsonl"
        if reuses.exists():
            seen = set()
            with reuses.open(encoding="utf-8") as stream:
                for line in stream:
                    reuse = json.loads(line)
                    response_path, receipt = attempts[reuse["attempt_id"]]
                    if (reuse["campaign_id"] != campaign_id or reuse["response"] != response_path
                            or reuse["source_call_id"] != receipt["call_id"] or not reuse["call_id"]
                            or reuse["call_id"] == receipt["call_id"] or reuse["call_id"] in seen
                            or receipt["http"] != 200 or receipt.get("failure")
                            or (receipt.get("lifecycle") == 3 and reuse.get("invocation") != receipt["invocation"])):
                        raise UnsafeResume("Vínculo de reutilização divergente")
                    seen.add(reuse["call_id"])
    except UnsafeResume:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise UnsafeResume(f"Integridade da tentativa anterior não confirmada: {error}") from error
    return verified


def recover_response(folder: Path, campaign_id, invocation, body_hash, matches_body, retry_status,
                     *, retry_generation_limit=False, retry_uncertain=False, retry_balance_denial=False):
    compatible = []
    prior = []
    for receipt_path, receipt, reservation, payload in reconcile_attempts(
            folder, campaign_id, retry_uncertain=retry_uncertain, retry_balance_denial=retry_balance_denial):
        if reservation.get("invocation") != invocation:
            continue
        if reservation["wire_body_sha256"] != body_hash:
            raise UnsafeResume(f"Corpo da chamada divergente na retomada: {receipt_path.name}")
        outcome = receipt.get("physical_send_outcome")
        if outcome == "not_started":
            continue
        prior.append(receipt)
        if receipt.get("http") == 200 and not receipt.get("failure"):
            compatible.append((receipt_path, receipt, payload))
        elif not retryable_failure(receipt, retry_status, retry_generation_limit, retry_uncertain=retry_uncertain,
                                   retry_balance_denial=retry_balance_denial):
            raise UnsafeResume(f"Tentativa concluída fora da política de retentativa: {receipt_path.name}")
    if not compatible:
        return None, len(prior)
    if len(compatible) != 1 or prior[-1] is not compatible[0][1]:
        raise UnsafeResume("Sequência de tentativas incompatível com uma resposta concluída")
    receipt_path, receipt, payload = compatible[0]
    response = receipt_path.with_name(receipt_path.name.replace("-receipt", "-response"))
    raw_response = response if receipt.get("exact_response_json") else response.with_suffix(".bin")
    try:
        if payload is None or not matches_body(payload):
            raise UnsafeResume("Resposta anterior concluída sem conteúdo estruturado reaproveitável")
        content = raw_response.read_bytes()
        if sha256(content).hexdigest() != receipt["received_body_sha256"]:
            raise UnsafeResume("Corpo original da resposta mudou após a conferência")
        recovered = receipt_path, receipt, httpx.Response(200, content=content,
                                                         headers={"Content-Type": "application/json"})
        return recovered, len(prior)
    except OSError as error:
        raise UnsafeResume("Arquivos obrigatórios da tentativa anterior indisponíveis") from error
