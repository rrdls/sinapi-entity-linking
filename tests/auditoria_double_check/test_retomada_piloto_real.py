"""Replay regression cases from the restored pilot without sending requests."""

from copy import deepcopy
import gzip
import json
import os
from pathlib import Path

import pytest

from evaluation_kg.benchmark_artifacts import current_result, digest_file
from evaluation_kg.campaign_freeze import read_json
from evaluation_kg.campaign_integrity import object_json, validate_evidence, validate_qdrant_http, validate_selection
from evaluation_kg.campaign_resume import reconcile_attempts, recover_response

LINS = "ind-lins-escola-mem-S18-U01"
LIMITS = (5, 10, 15, 20, 25)
QDRANT_CASES = (
    ("gemini", "dense", 5), ("gemini", "sparse", 5), ("gemini", "hybrid", 5),
    ("nano", "hybrid", 5), ("inkling", "hybrid", 5),
)
GROUP_CASES = tuple((model, "chain-kg", k) for model in ("gemini", "nano") for k in LIMITS)


@pytest.fixture(scope="module")
def restored_pilot():
    location = os.environ.get("COSTLINK_RESTORED_REAL_PILOT")
    if not location:
        pytest.skip("Aponte COSTLINK_RESTORED_REAL_PILOT para a restauração do piloto interrompido")
    return Path(location)


def read_case(root, model, method, k):
    family = "chain-kg" if method == "chain-kg" else "baseline"
    path, = (root / model / family / "results").glob(f"*-{method}-k{k}/{LINS}.json")
    return path, read_json(path), read_json(path.with_name("manifest.json"))["inputs"][LINS]


@pytest.mark.parametrize("model,method,k", QDRANT_CASES + GROUP_CASES)
def test_contraexemplos_reais(restored_pilot, model, method, k):
    path, record, plan = read_case(restored_pilot, model, method, k)
    fingerprint = digest_file(path)
    assert record["status"] == "success"
    validate_evidence(record, path, plan["condition"])
    assert current_result(path, LINS, plan) == record
    assert digest_file(path) == fingerprint


def test_preserva_35_resultados_e_reconcilia_56_tentativas(restored_pilot):
    successes = {}
    for path in restored_pilot.glob("*/*/results/*/ind*.json"):
        record = read_json(path)
        if record["status"] != "success":
            continue
        successes[path] = digest_file(path)
        plan = read_json(path.with_name("manifest.json"))["inputs"][path.stem]
        assert current_result(path, path.stem, plan) == record
    assert len(successes) == 35
    assert all(digest_file(path) == digest for path, digest in successes.items())
    campaign = read_json(restored_pilot / "configuracao-nova.json")["campaign_id"]
    receipts = [entry for lane in restored_pilot.glob("*/http/*")
                for entry in reconcile_attempts(lane, campaign, recover_not_started=False)]
    assert len({r["attempt_id"] for _, r, _, _ in receipts}) == len(receipts) == 56
    assert len({r["response_id"] for _, r, _, _ in receipts}) == 56
    assert all(r["physical_send_outcome"] == "response_persisted" for _, r, _, _ in receipts)
    assert sum(r["charged_usd"] for _, r, _, _ in receipts) == pytest.approx(0.049483072, abs=3e-9)


@pytest.mark.parametrize("change", ("omit_query", "unlink_query", "change_auxiliary_path", "reverse_points"))
def test_qdrant_continua_rejeitando_vinculos_incoerentes(restored_pilot, change):
    _, record, _ = read_case(restored_pilot, "gemini", "dense", 5)
    trace = read_json(restored_pilot / record["trace"]["campaign_relative_path"])
    retrieval = next(step for step in trace["steps"] if step["step"] == "retrieval_qdrant")
    root = restored_pilot / "retrieval-audit"
    with gzip.open(root / retrieval["output"]["precomputed_retrieval"]["events"], "rt") as stream:
        journal = list(map(json.loads, stream))
    events = [event for event in journal if event["type"] == "qdrant_http"]
    query, = (event for event in journal if event["type"] == "qdrant_query")
    points = object_json(root, query["points"])
    auxiliary, wire = events
    assert auxiliary["method"] == "GET" and wire["method"] == "POST"
    if change == "omit_query":
        events.remove(wire)
    elif change == "unlink_query":
        wire["scope"].pop("qdrant_query_id")
    elif change == "change_auxiliary_path":
        auxiliary["path"] += "/points"
    elif change == "reverse_points":
        points.reverse()
    with pytest.raises(ValueError, match="Qdrant"):
        validate_qdrant_http(root, events, query, object_json(root, query["request"]), points)


def test_grupo_singular_nao_pode_ser_omitido_do_rastro(restored_pilot):
    _, record, _ = read_case(restored_pilot, "gemini", "chain-kg", 5)
    trace = read_json(restored_pilot / record["trace"]["campaign_relative_path"])
    step = next(step for step in trace["steps"] if step["step"] == "functional_group_classification")
    decision = deepcopy(step["decision_audit"])
    assert decision["structured_response"]["group"] is not None
    assert len(decision["selection"]["indicated"]) == 2
    decision["selection"]["indicated"].pop()
    with pytest.raises(ValueError, match="Identificadores decisórios divergentes"):
        validate_selection(step, decision)


def test_recupera_seis_respostas_dos_cinco_resultados_qwen_interrompidos(restored_pilot):
    campaign = read_json(restored_pilot / "configuracao-nova.json")["campaign_id"]
    lane = restored_pilot / "qwen" / "http" / f"chain-kg-{LINS}"
    for k in LIMITS:
        _, record, _ = read_case(restored_pilot, "qwen", "chain-kg", k)
        assert record["status"] == "error"
    entries = reconcile_attempts(lane, campaign, recover_not_started=False)
    assert len(entries) == 6
    final_limits = []
    for path, receipt, reservation, original in entries:
        recovered, attempts = recover_response(
            lane, campaign, reservation["invocation"], reservation["wire_body_sha256"],
            lambda data: isinstance(json.loads(data["choices"][0]["message"]["content"]), dict),
            {408, 429, 500, 502, 503, 504},
        )
        assert attempts == 1
        saved_path, saved_receipt, response = recovered
        assert saved_path == path and saved_receipt == receipt and response.json() == original
        if receipt["stage"] == "DisambiguationResultTop1":
            final_limits.append(reservation["invocation"][2])
    assert final_limits == [5]
