"""Exercise native CostLink-KG with simulated variants of final responses."""

import json
import os
from pathlib import Path
import subprocess
import sys

import httpx

from evaluation_kg.benchmark_artifacts import atomic_json, digest_file
from evaluation_kg.campaign_integrity import validate_evidence
from evaluation_kg.campaign_resume import recover_response
from test_parallel_campaign_resume import CAMPAIGN, SERVICE, executor_module, fixture_retrieval, mock_endpoint

ROOT = Path(__file__).resolve().parents[2]


def simulate(work):
    os.environ.update(OPENROUTER_API_KEY="fixture-offline", PYTHON_DOTENV_DISABLED="1")
    executor = executor_module()
    executor.WORK = work
    executor.CAMPAIGN_ID = CAMPAIGN
    executor.NEW_CAMPAIGN = True
    executor.AUTHORIZED_USD = 1
    executor.reference.ENDPOINT = "http://graph.fixture/repositories/case"
    settings = json.loads(executor.REGISTER.read_bytes())["configuracao"]
    fixture_retrieval(executor, settings)
    mock_endpoint(executor, "qwen")
    mocked = httpx.HTTPTransport.handle_request

    def configured_response(transport, request):
        response = mocked(transport, request)
        body = json.loads(request.content)
        if body["response_format"]["json_schema"]["name"] not in ("DisambiguationResultTop1", "BaselineRerankResultTop1"):
            return response
        k = executor.AUDIT_SCOPE.get()["k"]
        payload = response.json()
        message = payload["choices"][0]["message"]
        value = json.loads(message["content"])
        if k in (5, 10):
            value["candidates"][0]["code"] = "987654" if k == 5 else " 987654 "
        elif k == 20:
            value["diagnostico"] = 42
        elif k == 25:
            value = {"candidates": [], "diagnostico": None}
        message["content"] = json.dumps(value, ensure_ascii=False)
        return httpx.Response(200, request=request, json=payload)

    httpx.HTTPTransport.handle_request = configured_response
    jobs = [{"chunk": {"chunk_id": SERVICE, "input_origin": "memorial", "text": "Serviço-alvo: tubo de 40 mm"},
             "gold": {"chunk_id": SERVICE, "gold_items": [{"gold_disambiguation": [{"code": "123"}]}]},
             "project": "sintético", "region": "sintético"}]
    atomic_json(work / "configuracao-nova.json", {
        "campaign_id": CAMPAIGN,
        "inputs": {"avaliacao/REGISTRO-AVALIACAO-INDEPENDENTE.json": digest_file(executor.REGISTER)},
    })
    plans = {"qwen": executor.create_plans(jobs, "qwen", settings["modelos"]["qwen"], settings, {})}
    executor.run_batch("qwen", 0, settings, plans, 1, executor.Budget(cap=1))


def test_costlink_inadmissibilidade_abstencao_e_diagnostico_no_executor(tmp_path, monkeypatch):
    work = tmp_path / "fixture"
    work.mkdir()
    env = dict(os.environ, FIXTURE_PILOT="", PYTHON_DOTENV_DISABLED="1",
               PYTHONPATH=os.pathsep.join(str(p) for p in (
                   ROOT / "tests/offline", ROOT / "src", ROOT, ROOT / "scripts", ROOT / "tests/evaluation_kg",
               )))
    child = subprocess.run([sys.executable, str(Path(__file__).resolve()), str(work)],
                           env=env, capture_output=True, text=True, timeout=80)
    assert child.returncode == 0, child.stderr + child.stdout[-5000:]

    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    from apurar_nova_campanha import individual, outcome_summary

    rows = {}
    observed_attempts = set()
    for k in (5, 10, 15, 20, 25):
        result_path, = work.glob(f"qwen/chain-kg/results/*-k{k}/{SERVICE}.json")
        record = json.loads(result_path.read_bytes())
        assert record["status"] == "success"
        item, = record["pipeline_result"]
        assert [entry["codigo_sinapi"] for entry in item["candidates"]] == ["123", "456"]
        rows[k] = individual(record, record["condition"], item, {"123"})
        trace = json.loads((work / record["trace"]["campaign_relative_path"]).read_bytes())
        stage = trace["steps"][-1]["decision_audit"]
        attempt, = stage["http_attempts"]
        observed_attempts.add(attempt["attempt_id"])
        receipt = work / "qwen/http" / Path(attempt["receipt"]).parent.name / Path(attempt["receipt"]).name
        request_path = receipt.with_name(receipt.name.replace("-receipt", "-request"))
        response = json.loads(receipt.with_name(receipt.name.replace("-receipt", "-response")).read_bytes())
        body = json.loads(request_path.read_bytes())
        reservation = json.loads(receipt.with_name(receipt.name.replace("-receipt", "-reservation")).read_bytes())
        recovered, count = recover_response(receipt.parent, CAMPAIGN, reservation["invocation"],
                                            digest_file(request_path),
                                            lambda stored: executor_module().reusable_response(stored, body), {503})
        assert count == 1 and recovered[2].json() == response
        assert validate_evidence(record, result_path, record["condition"])
    assert len(observed_attempts) == 5
    assert [rows[k]["outcome"] for k in rows] == ["invalid_output", "invalid_output", "correct", "correct", "empty"]
    assert rows[5]["inadmissible_codes"] == rows[10]["inadmissible_codes"] == ["987654"]
    assert outcome_summary(list(rows.values()))["hit_1"] == 2 / 5
    for method in ("dense", "sparse", "hybrid"):
        for k in (5, 10):
            path, = work.glob(f"qwen/baseline/results/*-{method}-k{k}/{SERVICE}.json")
            record = json.loads(path.read_bytes())
            assert validate_evidence(record, path, record["condition"])
            row = individual(record, record["condition"], record["pipeline_result"][0], {"123"})
            assert row["outcome"] == "invalid_output" and row["inadmissible_codes"] == ["987654"]
    physical = (work / "envios-simulados/qwen.jsonl").read_text().splitlines()
    assert len(physical) == len({json.loads(line)["response_id"] for line in physical}) == 25


if __name__ == "__main__":
    simulate(Path(sys.argv[1]))
