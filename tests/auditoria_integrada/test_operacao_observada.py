"""Offline fault injection for the audited executor, with no provider connection."""

from errno import ENOSPC
import importlib.util
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import httpx
import pytest

from decision_audit import ACTIVE_CALL
from src import retrieval_audit


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def experiment(tmp_path, monkeypatch):
    executor_path = ROOT / "analises/refinamento-pipeline-30-obras-20261128/executar_independente.py"
    spec = importlib.util.spec_from_file_location("independent_campaign_executor", executor_path)
    executor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(executor)
    monkeypatch.setattr(executor.reference, "STOP", Event())
    monkeypatch.setattr(executor, "CAMPAIGN_ID", "auditoria-sintetica")
    monkeypatch.setattr(executor, "NEW_CAMPAIGN", True)
    monkeypatch.setattr(executor, "WORK", tmp_path)
    monkeypatch.setattr(executor, "sleep", lambda _: None)
    settings = json.loads(executor.REGISTER.read_text())["configuracao"]["modelos"]["qwen"]
    model = settings["model"]
    raw = {
        "temperature": 0, "max_tokens": settings["max_tokens"], "model": model,
        "provider": {"require_parameters": True}, "reasoning": settings["reasoning"],
        "messages": [{"role": "user", "content": "Serviço-alvo: tubo de 40 mm."}],
        "response_format": {"json_schema": {"name": "Selection", "schema": {
            "type": "object", "required": ["candidates"], "properties": {"candidates": {"type": "array"}},
        }}},
    }
    sends = []
    settlements = []

    def provider_payload():
        return {
            "id": f"sim-{len(sends)}", "model": model, "provider": "simulado",
            "choices": [{"message": {"content": '{"candidates":[]}'}, "finish_reason": "stop"}],
            "usage": {"cost": 0, "prompt_tokens": 50, "completion_tokens": 8},
        }

    def wire(_transport, request):
        sends.append(str(request.url))
        return httpx.Response(200, json=provider_payload(), request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", wire)
    transport = type("FixtureTransport", (executor.Transport,), {"model": settings})
    budget = SimpleNamespace(reserve=lambda _: True, settle=lambda *a: settlements.append(a))

    def invoke(lane="primary", payload=None):
        token = ACTIVE_CALL.set({"call_id": f"call-{lane}", "http_attempts": []})
        try:
            with transport(tmp_path / lane, budget) as tx:
                request = httpx.Request("POST", "http://fixture.invalid/api/v1", json=payload or raw)
                return tx.handle_request(request)
        finally:
            ACTIVE_CALL.reset(token)

    return SimpleNamespace(executor=executor, invoke=invoke, raw=raw, wire=wire, sends=sends,
                           provider_payload=provider_payload, settlements=settlements, tmp=tmp_path)


@pytest.mark.parametrize("fault", ["open", "write", "serialization", "content"])
def test_diario_incompleto_nao_interdita_envio(fault, experiment, monkeypatch):
    error = OSError(ENOSPC, "falta de espaço simulada")
    if fault == "open":
        def open_failure(*args, **kwargs):
            raise error
        monkeypatch.setattr(retrieval_audit.gzip, "open", open_failure)
    with retrieval_audit.audit_run(experiment.tmp / "diario", service_id="sim") as diary:
        if fault == "write":
            class FailingStream:
                def write(self, _value):
                    raise error
                def close(self):
                    original.close()

            original = diary.stream
            diary.stream = FailingStream()
            diary.emit("query")
        elif fault == "serialization":
            diary.emit("query", unsupported=object())
        elif fault == "content":
            def store_failure(*args):
                raise error
            monkeypatch.setattr(retrieval_audit, "store_content", store_failure)
            assert diary.content(b"synthetic", "fixture") is None
        assert diary.reference["status"] == "incomplete"
        assert experiment.invoke().status_code == 200
        assert not experiment.executor.reference.STOP.is_set()
    assert len(experiment.sends) == 1
    assert diary.reference["status"] == "incomplete"


def test_margem_de_armazenamento_bloqueia_envio(experiment, monkeypatch):
    monkeypatch.setattr(experiment.executor, "MIN_FREE_BYTES", 100)
    monkeypatch.setattr(experiment.executor, "disk_usage", lambda _: SimpleNamespace(free=99))
    with pytest.raises(RuntimeError, match="Espaço livre"):
        experiment.invoke()
    assert experiment.sends == []
    assert experiment.executor.reference.STOP.is_set()


def test_falha_ao_reservar_antes_do_envio_nao_cobra_mas_debita_estimativa_transitoria(experiment, monkeypatch):
    original = experiment.executor.write

    def fail_reservation(path, value):
        if path.name.endswith("-reservation.json"):
            raise OSError(ENOSPC, "reserva não persistida")
        return original(path, value)

    monkeypatch.setattr(experiment.executor, "write", fail_reservation)
    with pytest.raises(OSError, match="reserva não persistida"):
        experiment.invoke()
    assert experiment.sends == []
    assert experiment.settlements[0][0] == experiment.settlements[0][1] > 0
    assert not experiment.executor.reference.STOP.is_set()


@pytest.mark.parametrize("file_kind", ["response", "receipt"])
def test_falha_de_persistencia_apos_resposta_permite_outra_fila_antes_do_bloqueio(file_kind, experiment, monkeypatch):
    module = experiment.executor
    atomic_original, write_original = module.atomic_bytes, module.write

    def fail_raw(path, data):
        if file_kind == "response" and path.parent.name == "primary" and path.name.endswith("-response.json"):
            raise OSError(ENOSPC, "resposta não persistida")
        return atomic_original(path, data)

    def fail_receipt(path, value):
        if file_kind == "receipt" and path.parent.name == "primary" and path.name.endswith("-receipt.json"):
            raise OSError(ENOSPC, "recibo não persistido")
        return write_original(path, value)

    monkeypatch.setattr(module, "atomic_bytes", fail_raw)
    monkeypatch.setattr(module, "write", fail_receipt)
    with pytest.raises(OSError):
        experiment.invoke()
    assert len(experiment.sends) == 1
    assert not module.reference.STOP.is_set()
    assert experiment.invoke("outra-fila").status_code == 200
    assert len(experiment.sends) == 2
    with pytest.raises(module.UnsafeResume, match="desfecho incerto"):
        experiment.invoke()
    assert len(experiment.sends) == 2
    assert module.reference.STOP.is_set()


def test_envio_com_desfecho_incerto_tem_recibo_e_bloqueia_retry(experiment, monkeypatch):
    def timeout(*args):
        experiment.sends.append("envio de teste")
        raise httpx.ReadTimeout("envio anterior sem confirmação")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", timeout)
    with pytest.raises(httpx.ReadTimeout):
        experiment.invoke()
    assert len(experiment.sends) == 1
    receipt, = (experiment.tmp / "primary").glob("*-receipt.json")
    raw = json.loads(receipt.read_text())
    assert raw["physical_send_outcome"] == "uncertain"
    assert raw["charged_usd"] > 0 and raw["reported_cost_usd"] is None
    assert experiment.executor.reference.STOP.is_set()


def test_reserva_sem_recibo_interdita_reenvio_antes_de_tocar_transporte(experiment):
    lane = experiment.tmp / "primary"
    lane.mkdir()
    (lane / "0001-reservation.json").write_text(json.dumps({
        "campaign_id": experiment.executor.CAMPAIGN_ID, "invocation": ["Selection", 1],
    }))
    with pytest.raises(experiment.executor.UnsafeResume, match="desfecho incerto"):
        experiment.invoke()
    assert experiment.sends == []


def test_retry_de_resposta_cobrada_mas_invalidada_gera_quatro_tentativas_fisicas(experiment, monkeypatch):
    def billed_invalid(_self, request):
        experiment.sends.append(str(request.url))
        payload = experiment.provider_payload()
        payload["choices"][0]["message"]["content"] = "não é JSON"
        payload["usage"]["cost"] = .001
        return httpx.Response(200, request=request, json=payload)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", billed_invalid)
    assert experiment.invoke().status_code == 502
    receipts = [json.loads(path.read_text()) for path in (experiment.tmp / "primary").glob("*-receipt.json")]
    assert len(experiment.sends) == len(receipts) == 4
    assert {r["failure"] for r in receipts} == {"invalid_completion"}
    assert sum(r["reported_cost_usd"] for r in receipts) == pytest.approx(.004)


def test_resposta_confirmada_recupera_em_duas_retomadas_sem_novos_envios(experiment):
    assert experiment.invoke().status_code == 200
    assert experiment.invoke().status_code == 200
    assert experiment.invoke().status_code == 200
    reuses = [json.loads(line) for line in (experiment.tmp / "primary/reuses.jsonl").read_text().splitlines()]
    assert len(reuses) == 2
    assert len({e["attempt_id"] for e in reuses}) == len(experiment.sends) == 1


@pytest.mark.parametrize(("finish", "content", "refusal", "expected"), [
    ("length", None, None, "generation_limit"),
    ("content_filter", None, None, "provider_refusal"),
    ("stop", "", "recusa simulada", "provider_refusal"),
    ("stop", '{"candidates":[]}', None, None),
])
def test_transporte_distingue_abstencao_limite_e_recusa(finish, content, refusal, expected, experiment, monkeypatch):
    def endpoint(_self, request):
        payload = experiment.provider_payload()
        payload["choices"][0]["finish_reason"] = finish
        payload["choices"][0]["message"].update(content=content, refusal=refusal)
        experiment.sends.append("teste")
        return httpx.Response(200, json=payload, request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", endpoint)
    final = experiment.invoke()
    receipt, = (experiment.tmp / "primary").glob("*-receipt.json")
    assert json.loads(receipt.read_text())["failure"] == expected
    assert final.status_code == (200 if expected is None else 422)


def test_gravacao_do_rastro_falha_sem_interditar_fila_irma(experiment, monkeypatch):
    from semantic_baseline import benchmark_runner

    def fail(self, *, status, error=None):
        raise OSError(ENOSPC, "rastro não persistido")

    monkeypatch.setattr(benchmark_runner, "TRACES_DIR", experiment.tmp / "traces")
    monkeypatch.setattr(benchmark_runner.LocalTraceRecorder, "write", fail)
    row = benchmark_runner.run_benchmark_chunk_item(
        {"chunk_id": "fixture", "text": "Serviço-alvo: tubo"}, None, model_key="qwen3.8-flash",
        experiment_id="offline", project_name=None, collection_name="fixture",
        qdrant_url="http://fixture.invalid", dense_provider="fixture", dense_model="fixture",
        dense_vector_size=2, dense_base_url=None, dense_api_key=None, retrieval_mode="dense", top_k=5,
        sinapi_classes=["INHI"], disambiguation_mode="llm", disambiguation_top_k=1, temperature=0,
        reasoning_effort=None, langfuse_enabled=False, local_trace_enabled=True, precomputed_candidates=[],
    )
    assert row["status"] == "success"
    assert "rastro não persistido" in row["trace"]["write_error"]
    assert not experiment.executor.reference.STOP.is_set()
    assert experiment.invoke("outra-fila").status_code == 200
