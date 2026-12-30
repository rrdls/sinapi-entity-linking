"""Offline fault injection for the audited executor, with no provider connection."""

from errno import ENOSPC
import importlib.util
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from decision_audit import ACTIVE_CALL
import evidence_persistence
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
    monkeypatch.setattr(evidence_persistence, "_failure_handler", None)
    executor.guard_persistence()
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
        token = ACTIVE_CALL.set({"call_id": uuid4().hex, "http_attempts": []})
        try:
            with transport(tmp_path / lane, budget) as tx:
                request = httpx.Request("POST", "http://fixture.invalid/api/v1", json=payload or raw)
                return tx.handle_request(request)
        finally:
            ACTIVE_CALL.reset(token)

    return SimpleNamespace(executor=executor, invoke=invoke, raw=raw, wire=wire, sends=sends, settings=settings,
                           provider_payload=provider_payload, settlements=settlements, tmp=tmp_path)


@pytest.mark.parametrize("retomada", [False, True])
def test_campanha_integral_refaz_resposta_perdida_com_reserva(experiment, monkeypatch, retomada):
    executor = experiment.executor
    physical = []

    def wire(transport, request):
        physical.append(request.content)
        if len(physical) == 1:
            raise httpx.ReadError("resposta perdida", request=request)
        return experiment.wire(transport, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", wire)
    if retomada:
        with pytest.raises(httpx.ReadError):
            experiment.invoke()
        assert executor.reference.STOP.is_set()
        executor.reference.STOP.clear()
    monkeypatch.setattr(executor, "FULL_OPERATION", {"retry_generation_rounds": True})
    response = experiment.invoke()
    assert response.status_code == 200
    assert len(physical) == 2 and physical[0] == physical[1]
    records = executor.reconcile_attempts(experiment.tmp / "primary", executor.CAMPAIGN_ID, retry_uncertain=True)
    _, lost, reservation, payload = records[0]
    assert payload is None and lost["physical_send_outcome"] == "uncertain"
    assert lost["cost_status"] == "unknown" and lost["charged_usd"] == reservation["bound"] > 0
    assert records[1][1]["http"] == 200
    assert not executor.reference.STOP.is_set()


def test_fechamento_registra_estado_sem_gerar_resumos(experiment, monkeypatch):
    from collections import Counter

    executor = experiment.executor
    monkeypatch.setattr(executor, "configure", lambda *args: None)
    monkeypatch.setattr(executor, "observe", lambda *args, **kwargs: Counter(success=1, missing=19))
    monkeypatch.setattr(executor, "STOP_REASON", "saldo")

    def unexpected_report(*args):
        pytest.fail("O encerramento não deve gerar relatórios")

    monkeypatch.setattr(executor.reference, "EXPERIMENTS", {"chain-kg": {5: "fixture"}})
    monkeypatch.setattr(executor.reference.chain, "save_report", unexpected_report)
    monkeypatch.setattr(executor.reference.baseline, "save_report", unexpected_report)
    executor.finalize([{}], {"modelos": {"qwen": {}}, "registros_planejados": 20}, {"qwen": ([], {}, {})})
    state = json.loads((experiment.tmp / "estado.json").read_bytes())
    assert state["parada"] == "saldo" and state["resultados"] == {"qwen": {"success": 1, "missing": 19}}


def test_resume_confere_identidade_e_adia_rastros_na_campanha_integral(experiment, monkeypatch):
    executor = experiment.executor
    monkeypatch.setattr(executor, "FULL_OPERATION", {"retry_generation_rounds": True})
    path = experiment.tmp / "resultado.json"
    plan = {"fingerprint": "condição congelada", "gold_items": [], "condition": {"k": 15}}
    row = {"chunk_id": "serviço", "experiment_fingerprint": plan["fingerprint"], "gold_items": [],
           "condition": plan["condition"], "pipeline_result": [], "status": "success"}
    executor.write(path, row)
    assert executor.resume_result(path, "serviço", plan) == row
    assert executor.current_result(path, "serviço", plan) is None
    assert executor.resume_result(path, "serviço", plan | {"condition": {"k": 20}}) is None


@pytest.mark.parametrize("upstream_status", [200, 403])
def test_403_da_resposta_afeta_so_a_condicao(experiment, monkeypatch, upstream_status):
    executor = experiment.executor
    monkeypatch.setattr(executor, "FULL_OPERATION", {"retry_generation_rounds": True})

    def blocked(_transport, request):
        payload = experiment.provider_payload() | {"choices": [
            {"finish_reason": "error", "error": {"code": 403, "message": "saída bloqueada"}},
        ]}
        return httpx.Response(upstream_status, json=payload, request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)
    token = retrieval_audit.CONTEXT.set({"k": 25})
    try:
        assert experiment.invoke("qwen/http/chain-kg-servico").status_code == 403
    finally:
        retrieval_audit.CONTEXT.reset(token)
    condition = {"model_slug": "qwen", "method": "chain-kg", "k": 25}
    assert executor.reference.STOP.is_set() == (upstream_status == 403)
    executor.PROVIDER_BLOCKS.clear()
    executor.Budget()
    skip = executor.skip_provider_blocks(lambda *args, **kwargs: False)
    assert skip("qwen", "servico", planned_input={"condition": condition}) == (upstream_status == 200)
    assert not skip("qwen", "outro", planned_input={"condition": condition})
    assert not skip("qwen", "servico", planned_input={"condition": condition | {"k": 20}})


@pytest.mark.parametrize("charged", [False, True])
def test_retomada_apos_402_distingue_recusa_sem_cobranca(experiment, monkeypatch, charged):
    executor = experiment.executor
    monkeypatch.setattr(executor, "FULL_OPERATION", {"retry_generation_rounds": True})
    sends = []

    def wire(transport, request):
        sends.append(request.content)
        if len(sends) == 1:
            body = {"error": {"code": 402, "message": "saldo insuficiente"}}
            if charged:
                body["usage"] = {"cost": 0.001}
            return httpx.Response(402, json=body, request=request)
        return experiment.wire(transport, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", wire)
    assert experiment.invoke().status_code == 402
    assert executor.reference.STOP.is_set()
    executor.reference.STOP.clear()
    if charged:
        with pytest.raises(executor.UnsafeResume, match="fora da política"):
            experiment.invoke()
        assert len(sends) == 1
    else:
        assert experiment.invoke().status_code == 200
        assert len(sends) == 2 and sends[0] == sends[1]
        assert not executor.reference.STOP.is_set()


def test_margem_revisada_so_no_volume_windows(experiment, monkeypatch):
    executor = experiment.executor
    gib = 1024**3
    windows = Path("/mnt/c")
    available = {experiment.tmp: 8 * gib, windows: 2 * gib}
    monkeypatch.setattr(executor, "STORAGE_VOLUME", windows)
    monkeypatch.setattr(executor, "STORAGE_VOLUME_MIN_FREE_BYTES", 2 * gib)
    monkeypatch.setattr(executor, "MIN_FREE_BYTES", 8 * gib)
    monkeypatch.setattr(executor.os.path, "ismount", lambda path: path == windows)
    monkeypatch.setattr(executor, "disk_usage", lambda path: SimpleNamespace(free=available[path]))
    assert executor.storage_available()
    available[windows] -= 1
    assert not executor.storage_available()
    available[windows] += 1
    available[experiment.tmp] -= 1
    assert not executor.storage_available()


@pytest.mark.parametrize("fault", ["open", "write", "serialization", "content"])
def test_diario_incompleto_interdita_envio(fault, experiment, monkeypatch):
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
        with pytest.raises(RuntimeError, match="interrompida"):
            experiment.invoke()
        assert experiment.executor.reference.STOP.is_set()
    assert experiment.sends == []
    assert diary.reference["status"] == "incomplete"


def test_margem_de_armazenamento_bloqueia_envio(experiment, monkeypatch):
    monkeypatch.setattr(experiment.executor, "MIN_FREE_BYTES", 100)
    monkeypatch.setattr(experiment.executor, "disk_usage", lambda _: SimpleNamespace(free=99))
    with pytest.raises(RuntimeError, match="Espaço livre"):
        experiment.invoke()
    assert experiment.sends == []
    assert experiment.executor.reference.STOP.is_set()


def test_falha_ao_reservar_antes_do_envio_nao_cobra_e_interdita(experiment, monkeypatch):
    original = experiment.executor.write

    def fail_reservation(path, value):
        if path.name.endswith("-reservation.json"):
            raise OSError(ENOSPC, "reserva não persistida")
        return original(path, value)

    monkeypatch.setattr(experiment.executor, "write", fail_reservation)
    with pytest.raises(OSError, match="reserva não persistida"):
        experiment.invoke()
    assert experiment.sends == []
    assert experiment.settlements[0][0] > 0 and experiment.settlements[0][1] == 0
    assert experiment.executor.reference.STOP.is_set()


@pytest.mark.parametrize("file_kind", ["response", "receipt"])
def test_falha_de_persistencia_apos_resposta_interdita_outra_fila(file_kind, experiment, monkeypatch):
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
    assert module.reference.STOP.is_set()
    with pytest.raises(RuntimeError, match="interrompida"):
        experiment.invoke("outra-fila")
    assert len(experiment.sends) == 1
    module.reference.STOP.clear()  # Retomada em outro processo.
    with pytest.raises(module.UnsafeResume, match="desfecho incerto"):
        experiment.invoke()
    assert len(experiment.sends) == 1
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
    with pytest.raises(experiment.executor.UnsafeResume, match="Limite de tentativas"):
        experiment.invoke()
    assert len(experiment.sends) == 4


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


@pytest.mark.parametrize("scenario", ["new", "resume", "exhausted", "refused", "other_model", "not_authorized"])
def test_retentativa_de_truncamento_autorizada(experiment, monkeypatch, scenario):
    executor = experiment.executor
    if scenario not in {"other_model", "not_authorized"}:
        settings = json.loads(executor.REGISTER.read_text())["configuracao"]["modelos"]["inkling"]
        experiment.settings.update(settings)
        experiment.raw.update({k: settings[k] for k in ("model", "reasoning", "max_tokens")})
    payloads = []

    def endpoint(_self, request):
        experiment.sends.append(request.content)
        payload = experiment.provider_payload()
        payload["model"] = experiment.settings["model"]
        choice = payload["choices"][0]
        if scenario == "refused":
            choice.update(finish_reason="content_filter")
        elif (len(experiment.sends) == 1
              or (scenario == "exhausted" and len(experiment.sends) <= 4)):
            choice.update(finish_reason="length")
        payloads.append(choice["finish_reason"])
        return httpx.Response(200, json=payload, request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", endpoint)
    if scenario == "resume":
        assert experiment.invoke().status_code == 422
    monkeypatch.setattr(executor, "GENERATION_RETRY", scenario != "not_authorized")
    if scenario in {"new", "resume", "other_model"}:
        assert experiment.invoke().status_code == 200
        assert experiment.invoke().status_code == 200
        assert payloads == ["length", "stop"]
    elif scenario == "exhausted":
        assert experiment.invoke().status_code == 422
        assert not executor.reference.STOP.is_set()
        assert experiment.invoke().status_code == 200
        assert experiment.invoke().status_code == 200
        assert not executor.reference.STOP.is_set()
        assert payloads == ["length"] * 4 + ["stop"]
    else:
        assert experiment.invoke().status_code == 422
        assert len(payloads) == 1
    assert len(set(experiment.sends)) == 1
    receipts = sorted((experiment.tmp / "primary").glob("*-receipt.json"))
    assert len(receipts) == len(payloads)
    if scenario == "exhausted":
        assert [json.loads(path.read_bytes()).get("retry_round", 1) for path in receipts] == [1, 1, 1, 1, 2]


def test_nova_rodada_roda_apos_os_demais_lotes(experiment, monkeypatch):
    executor = experiment.executor
    observed = []
    delay = []

    def run_batch(_slug, start, _settings, _plans, _workers, _budget):
        observed.append(start)
        return start != 0 or observed.count(0) > 1

    event = SimpleNamespace(is_set=lambda: False, wait=delay.append)
    monkeypatch.setattr(executor, "GENERATION_RETRY", True)
    monkeypatch.setattr(executor, "PARALLEL_BUDGET", SimpleNamespace(event=event))
    monkeypatch.setattr(executor, "run_batch", run_batch)
    executor.parallel_model("inkling", [0, 16], 1)
    assert observed == [0, 16, 0]
    assert delay == [60]


def test_paralelismo_revisado_preserva_escopo_e_fronteiras(experiment, monkeypatch):
    executor = experiment.executor
    root = experiment.tmp
    frozen = {"campaign_id": "fixture"}
    rows = [{"chunk": {"chunk_id": f"service-{number}"}} for number in range(96)]
    executor.write(root / "configuracao-nova.json", frozen)
    monkeypatch.setattr(executor, "AUTHORIZED_USD", 96)
    args = SimpleNamespace(controlled_batch=False, full_campaign=True, parallel_models=True, workers=1)
    assert executor.bind_scope(args, frozen, rows) == rows
    scope = root / "escopo-atual.json"
    original = scope.read_bytes()
    executor.write(root / executor.PARALLELISM_RECORD, {
        "workers_per_model": 12, "batch_sizes": {"nano": 16, "gemini": 16, "inkling": 16, "qwen": 30},
        "qwen_legacy_until": 32,
    })
    with pytest.raises(ValueError, match="Paralelismo"):
        executor.bind_scope(args, frozen, rows)
    args.workers = 12
    assert executor.bind_scope(args, frozen, rows) == rows
    assert scope.read_bytes() == original
    assert executor.batch_layout("gemini") == (0, 16)
    assert executor.batch_layout("qwen") == (32, 30)

    batches = []
    monkeypatch.setattr(executor, "configure", lambda *_: None)
    monkeypatch.setattr(executor, "observe", lambda selected, _: batches.append(len(selected)) or {"success": 0})
    monkeypatch.setattr(executor, "available_credit", lambda: 1)
    monkeypatch.setattr(executor, "record_launch", lambda *_: None)
    monkeypatch.setattr(executor, "ProcessPoolExecutor",
                        lambda **_: (_ for _ in ()).throw(InterruptedError("filas planejadas")))
    settings = {"modelos": {"qwen": {}}}
    with pytest.raises(InterruptedError, match="filas planejadas"):
        executor.run_parallel(rows, settings, {"qwen": (rows, {}, {})}, 12)
    assert batches == [16, 16, 30, 30, 4]


@pytest.mark.parametrize("revisa_nano", [False, True])
def test_capacidades_individuais_preservam_lotes_anteriores(experiment, monkeypatch, revisa_nano):
    from concurrent.futures import Future

    executor = experiment.executor
    sizes = {"nano": 16, "gemini": 30, "inkling": 20, "qwen": 30}
    workers = {"nano": 12, "gemini": 20, "inkling": 16, "qwen": 20}
    executor.write(experiment.tmp / executor.MODEL_CAPACITY_RECORD, {
        "batch_sizes": sizes, "model_workers": workers,
        "legacy_until": {"nano": 0, "gemini": 32, "inkling": 16, "qwen": 0},
    })
    if revisa_nano:
        executor.write(experiment.tmp / executor.NANO_CAPACITY_RECORD, {
            "batch_sizes": sizes | {"nano": 20}, "model_workers": workers | {"nano": 16},
            "legacy_until": {"nano": 16, "gemini": 32, "inkling": 16, "qwen": 0},
        })
    submitted = {}

    class Pool:
        def __init__(self, *, max_workers, **kwargs):
            assert max_workers == 4

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def submit(self, target, slug, batches, count):
            submitted[slug] = batches, count
            future = Future()
            future.set_result(None)
            return future

    monkeypatch.setattr(executor, "configure", lambda *_: None)
    monkeypatch.setattr(executor, "observe", lambda *_: {"success": 0})
    monkeypatch.setattr(executor, "available_credit", lambda: 1)
    monkeypatch.setattr(executor, "record_launch", lambda *_: None)
    monkeypatch.setattr(executor, "ProcessPoolExecutor", Pool)
    rows = list(range(64))
    settings = {"modelos": {slug: {} for slug in workers}}
    executor.run_parallel(rows, settings, {slug: (rows, {}, {}) for slug in workers}, 12)
    nano = ([0, 16, 36, 56], 16) if revisa_nano else ([0, 16, 32, 48], 12)
    assert submitted == {"nano": nano, "gemini": ([0, 16, 32, 62], 20),
                         "inkling": ([0, 16, 36, 56], 16), "qwen": ([0, 30, 60], 20)}


@pytest.mark.parametrize(("funded", "ceiling", "expected_sends"), [
    (1.5, 2., [.8, .3]),
    (1., 2., [.8]),
    (1.5, 1., [.8]),
])
def test_recarga_confirmada_na_mesma_execucao(experiment, monkeypatch, funded, ceiling, expected_sends):
    from concurrent.futures import ThreadPoolExecutor
    from time import monotonic, sleep

    executor = experiment.executor
    submitted = []
    checked = []
    shared = {}

    class Pool(ThreadPoolExecutor):
        def __init__(self, *, max_workers, initargs, **kwargs):
            super().__init__(max_workers=max_workers)
            shared["budget"] = initargs[1]

    def account():
        checked.append(True)
        # Deliberately leave the usage counter stale on the refresh.
        return {"total_credits": 1. if len(checked) == 1 else funded, "total_usage": 0.}

    def send(*_):
        budget = shared["budget"]
        for bound in (.8, .3):
            deadline = monotonic() + 5
            while not budget.event.is_set():
                if budget.reserve(bound):
                    submitted.append(bound)
                    budget.settle(bound, bound)
                    break
                assert monotonic() < deadline
                sleep(.01)

    monkeypatch.setattr(executor, "FULL_OPERATION", {
        "batch_sizes": {"qwen": 1}, "model_workers": {"qwen": 1},
    })
    monkeypatch.setattr(executor, "AUTHORIZED_USD", ceiling)
    monkeypatch.setattr(executor, "configure", lambda *_: None)
    monkeypatch.setattr(executor, "observe", lambda *_: {"success": 0})
    monkeypatch.setattr(executor, "credit_account", account)
    monkeypatch.setattr(executor, "parallel_model", send)
    monkeypatch.setattr(executor, "ProcessPoolExecutor", Pool)
    executor.run_parallel([{}], {"modelos": {"qwen": {}}}, {"qwen": ([], {}, {})}, 1)
    assert submitted == expected_sends
    assert len(checked) == 2
    assert executor.STOP_REASON == (None if len(expected_sends) == 2 else "saldo")


def test_recarga_preserva_reservas_e_queda_de_saldo(experiment):
    from multiprocessing import get_context

    executor = experiment.executor
    budget = executor.SharedBudget(get_context("spawn"), .5, 1., refresh_credit=True)
    assert budget.reserve(.4)
    assert not budget.reserve(.2)
    assert not budget.refresh_requested.is_set()
    cap = executor.refreshed_cap(1., 1., 1.5, .65, budget.spent)
    assert cap == pytest.approx(1.12)
    budget.apply_credit(cap)
    assert budget.reserve(.2)
    cap = executor.refreshed_cap(cap, 1.5, 1.5, .1, budget.spent)
    assert cap == pytest.approx(.57)
    budget.apply_credit(cap)
    assert not budget.reserve(.05)
    assert not budget.refresh_requested.is_set()


def test_falha_do_rastro_interdita_fila_irma(experiment, monkeypatch):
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
    assert experiment.executor.reference.STOP.is_set()
    with pytest.raises(RuntimeError, match="interrompida"):
        experiment.invoke("outra-fila")
    assert experiment.sends == []


def test_retoma_reserva_pre_envio_sem_custo_e_sem_consumir_tentativa(experiment, monkeypatch):
    original = experiment.executor.write

    def fail_send_marker(path, value):
        if path.name.endswith("-send.json"):
            raise OSError(ENOSPC, "marco de envio não persistido")
        return original(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(experiment.executor, "write", fail_send_marker)
        with pytest.raises(OSError, match="marco de envio"):
            experiment.invoke()
    assert experiment.sends == []
    assert experiment.settlements[-1][1] == 0
    experiment.executor.reference.STOP.clear()
    assert experiment.invoke().status_code == 200
    receipts = [json.loads(path.read_bytes()) for path in sorted((experiment.tmp / "primary").glob("*-receipt.json"))]
    assert len(experiment.sends) == 1
    assert [data["physical_send_outcome"] for data in receipts] == ["not_started", "response_persisted"]
    assert receipts[0]["charged_usd"] == 0


def test_reconexao_anterior_ao_envio_e_contabilizada_sem_cobranca(experiment, monkeypatch):
    first = True

    def connection_then_recovery(transport, request):
        nonlocal first
        if first:
            first = False
            raise httpx.ConnectTimeout("conexão não estabelecida")
        return experiment.wire(transport, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", connection_then_recovery)
    assert experiment.invoke().status_code == 200
    receipts = [json.loads(path.read_bytes()) for path in sorted((experiment.tmp / "primary").glob("*-receipt.json"))]
    assert len(experiment.sends) == 1 and len(receipts) == 2
    assert receipts[0]["physical_send_outcome"] == "connection_failed"
    assert receipts[0]["cost_status"] == "not_charged" and receipts[0]["charged_usd"] == 0


def test_parada_compartilhada_recusa_nova_reserva_e_liquida_ja_admitida(experiment):
    from multiprocessing import get_context

    module = experiment.executor
    budget = module.SharedBudget(get_context("spawn"), 0, 1)
    assert budget.reserve(.1)
    budget.record_stop("armazenamento")
    with pytest.raises(RuntimeError, match="interrompida"):
        budget.reserve(.1)
    budget.settle(.1, .05)
    assert budget.spent == .05 and budget.values[1] == 0


def simulate_worker_failure(budget, fault_injected):
    from evidence_persistence import on_persistence_failure, required_write

    on_persistence_failure(lambda: budget.record_stop("armazenamento"))
    try:
        with required_write():
            raise OSError(ENOSPC, "falha de persistência no trabalhador")
    except OSError:
        fault_injected.set()


def verify_worker_admission(budget, fault_injected, outcomes):
    if not fault_injected.wait(10):
        outcomes.put("falha não sinalizada")
        return
    try:
        budget.reserve(.10)
    except RuntimeError:
        outcomes.put("bloqueada")
    else:
        outcomes.put("admitida")


def test_falha_de_gravacao_em_um_processo_bloqueia_os_tres_irmaos(experiment):
    from multiprocessing import get_context

    context = get_context("fork")
    budget = experiment.executor.SharedBudget(context, 0, 1)
    injected = context.Event()
    outcomes = context.Queue()
    siblings = [context.Process(target=verify_worker_admission, args=(budget, injected, outcomes)) for _ in range(3)]
    failed = context.Process(target=simulate_worker_failure, args=(budget, injected))
    workers = [*siblings, failed]
    for worker in workers:
        worker.start()
    try:
        assert [outcomes.get(timeout=15) for _ in siblings] == ["bloqueada"] * 3
        assert budget.spent == budget.values[1] == 0
    finally:
        for worker in workers:
            worker.join(2)
            if worker.is_alive():
                worker.terminate()
                worker.join(2)
    assert all(worker.exitcode == 0 for worker in workers)
