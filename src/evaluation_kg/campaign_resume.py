"""Recover exact responses from a prior attempt of the same logical invocation."""
from pathlib import Path

import httpx

from evaluation_kg.benchmark_artifacts import atomic_json, digest_file, read_result


class UnsafeResume(RuntimeError):
    pass


def recovery_scope(stage, scope):
    # Branch and journal UUIDs are assigned again after interruption.
    return [stage, *[scope.get(field) for field in (
        "method", "k", "classes", "group_id", "caderno", "normalized_component",
    )]]


def read_attempt(path, reservation):
    receipt_path = path.with_name(path.name.replace("-reservation", "-receipt"))
    receipt = read_result(receipt_path)
    if receipt is None and not receipt_path.exists() and reservation.get("lifecycle") == 2:
        send = path.with_name(path.name.replace("-reservation", "-send"))
        received = path.with_name(path.name.replace("-reservation", "-received"))
        prefix = path.name.removesuffix("-reservation.json")
        if not any(item.exists() for item in (send, received, path.with_name(prefix + "-response.json"),
                                               path.with_name(prefix + "-response.bin"))):
            receipt = {key: reservation[key] for key in (
                "hash", "stage", "attempt_id", "call_id", "campaign_id", "invocation",
            )} | {
                "lifecycle": 2, "physical_send_outcome": "not_started", "http": None,
                "charged_usd": 0, "reported_cost_usd": None, "cost_status": "not_charged",
                "finish": [], "usage": {}, "transport_error": "interrupted_before_send",
            }
            atomic_json(receipt_path, receipt)
    if receipt is None or receipt.get("physical_send_outcome") == "uncertain":
        raise UnsafeResume(f"Tentativa com desfecho incerto: {path.name}")
    return receipt_path, receipt


def recover_response(folder: Path, campaign_id, invocation, body_hash, matches_body, retry_status):
    compatible = []
    prior = []
    for path in sorted(folder.glob("*-reservation.json")):
        reservation = read_result(path)
        if not reservation or reservation.get("campaign_id") != campaign_id:
            raise UnsafeResume("Reserva ilegível ou vinculada a outra campanha")
        receipt_path, receipt = read_attempt(path, reservation)
        if reservation.get("invocation") != invocation:
            continue
        if reservation["wire_body_sha256"] != body_hash:
            raise UnsafeResume(f"Corpo da chamada divergente na retomada: {path.name}")
        outcome = receipt.get("physical_send_outcome")
        if outcome == "not_started":
            continue
        prior.append(receipt)
        if receipt.get("http") == 200 and not receipt.get("failure"):
            compatible.append((path, receipt_path, reservation, receipt))
        elif outcome != "connection_failed" and receipt.get("http") not in retry_status:
            raise UnsafeResume(f"Tentativa concluída fora da política de retentativa: {path.name}")
    if not compatible:
        return None, len(prior)
    if len(compatible) != 1:
        raise UnsafeResume("Há mais de uma resposta concluída para a mesma chamada lógica")
    reservation_path, receipt_path, reservation, receipt = compatible[0]
    request = reservation_path.with_name(reservation_path.name.replace("-reservation", "-request"))
    response = receipt_path.with_name(receipt_path.name.replace("-receipt", "-response"))
    raw_response = response if receipt.get("exact_response_json") else response.with_suffix(".bin")
    try:
        if (digest_file(request) != reservation["wire_body_sha256"]
                or digest_file(raw_response) != receipt["received_body_sha256"]
                or reservation["attempt_id"] != receipt["attempt_id"]
                or reservation["call_id"] != receipt["call_id"]
                or reservation["campaign_id"] != receipt["campaign_id"]):
            raise UnsafeResume("Integridade da tentativa anterior não confirmada")
        payload = read_result(response)
        if payload is None or not matches_body(payload):
            raise UnsafeResume("Resposta anterior concluída sem conteúdo estruturado reaproveitável")
        recovered = receipt_path, receipt, httpx.Response(200, content=raw_response.read_bytes(),
                                                         headers={"Content-Type": "application/json"})
        return recovered, len(prior)
    except OSError as error:
        raise UnsafeResume("Arquivos obrigatórios da tentativa anterior indisponíveis") from error
