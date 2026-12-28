import importlib.util
import json
from pathlib import Path

import pytest


def load_executor():
    path = Path(__file__).resolve().parents[2] / (
        "analises/refinamento-pipeline-30-obras-20261128/executar_independente.py"
    )
    spec = importlib.util.spec_from_file_location("independent_campaign_executor", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("status", "payload", "expected"),
    [
        (429, {}, (429, None)),
        (200, {"error": {"code": 429}}, (429, "provider_error")),
        (200, {"choices": [{"finish_reason": "error", "error": {"code": 429}}]},
         (429, "provider_error")),
        (200, {"choices": [{"finish_reason": "length"}]}, (422, "generation_limit")),
        (200, {"choices": [{"message": {"content": None}}]}, (502, "invalid_completion")),
        (200, {"choices": [{"message": {"content": "null"}}]}, (502, "invalid_completion")),
        (200, {"choices": []}, (502, "missing_completion")),
        (200, {"choices": [{"message": {"content": '{"candidates": []}'}}]}, (200, None)),
    ],
)
def test_completion_status_keeps_abstention_distinct_from_provider_failures(status, payload, expected):
    assert load_executor().completion_status(status, payload) == expected


def test_fixed_decisions_report_raw_and_validated_hits_separately(tmp_path, monkeypatch):
    runner = Path(load_executor().__file__).with_name("repetir_decisoes_fixas.py")
    monkeypatch.syspath_prepend(str(runner.parent))
    spec = importlib.util.spec_from_file_location("repeat_final_decisions", runner)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for attempt, code in enumerate(("89714", "89800"), start=1):
        (tmp_path / f"{attempt}-receipt.json").write_text(json.dumps({
            "http": 200, "finish": ["stop"], "response_id": str(attempt),
            "provider": "local-fixture", "response_model": "fixture",
        }))
        (tmp_path / f"{attempt}-response.json").write_text(json.dumps({
            "choices": [{"message": {"content": json.dumps({
                "candidates": [{"code": code, "description": "desc", "justification": "just"}],
            })}}],
        }))
    case = module.measure(tmp_path, 2, {"89714"}, {"89800"})
    assert case["same_route"] is True
    assert case["changed_raw_hit"] is True
    assert case["changed_validated_hit"] is False
    assert module.measure(tmp_path, 3, {"89714"}, {"89800"})["changed_raw_hit"] is None
