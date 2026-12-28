"""Recover exact responses from a prior attempt of the same logical invocation."""
from pathlib import Path

import httpx

from evaluation_kg.benchmark_artifacts import digest_file, read_result


class UnsafeResume(RuntimeError):
    pass


def recovery_scope(stage, scope):
    # Branch and journal UUIDs are assigned again after interruption.
    return [stage, *[scope.get(field) for field in (
        "method", "k", "classes", "group_id", "caderno", "normalized_component",
    )]]


def recover_response(folder: Path, campaign_id, invocation, body_hash, matches_body):
    compatible = []
    for path in folder.glob("*-reservation.json"):
        reservation = read_result(path)
        if not reservation or reservation.get("campaign_id") != campaign_id:
            raise UnsafeResume("Reserva ilegível ou vinculada a outra campanha")
        receipt_path = path.with_name(path.name.replace("-reservation", "-receipt"))
        receipt = read_result(receipt_path)
        if receipt is None or receipt.get("physical_send_outcome") == "uncertain":
            raise UnsafeResume(f"Tentativa com desfecho incerto: {path.name}")
        if reservation.get("invocation") == invocation:
            if reservation["wire_body_sha256"] != body_hash:
                raise UnsafeResume(f"Corpo da chamada divergente na retomada: {path.name}")
            if receipt.get("http") == 200 and receipt.get("finish") == ["stop"] and not receipt.get("failure"):
                compatible.append((path, receipt_path, reservation, receipt))
    if not compatible:
        return None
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
        return receipt_path, receipt, httpx.Response(200, content=raw_response.read_bytes(),
                                                    headers={"Content-Type": "application/json"})
    except OSError as error:
        raise UnsafeResume("Arquivos obrigatórios da tentativa anterior indisponíveis") from error
