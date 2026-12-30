"""Offline probes of the published implementation.

Tests named reproduz describe observed gaps. Their success preserves the
counterexample, and is not evidence that the corresponding gate is sound.
"""

import hashlib
import json
import os
from pathlib import Path
from shutil import copytree
import socket
import subprocess
import sys
from types import SimpleNamespace

import httpx
import pytest

from decision_audit import APPROVED_PROFILE
from evaluation_kg.benchmark_artifacts import current_result
from evaluation_kg.campaign_consumption import consumption, reported_tokens, usage_detail
from evaluation_kg.campaign_integrity import validate_evidence
from evaluation_kg.campaign_freeze import DEFINITIVE_INPUTS, DEFINITIVE_SOURCE, FULL_CAMPAIGN_OPERATION, read_fixture
from test_operacao_observada import experiment  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
PILOT_ID = "ind-lins-escola-mem-S18-U01"


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def update_trace(root, result_path, record, change):
    trace_path = root / record["trace"]["campaign_relative_path"]
    trace = read(trace_path)
    change(trace)
    write(trace_path, trace)
    record["trace"]["sha256"] = hashlib.sha256(trace_path.read_bytes()).hexdigest()
    write(result_path, record)


@pytest.fixture(scope="module")
def synthetic_pilot(tmp_path_factory):
    if location := os.environ.get("COSTLINK_SYNTHETIC_PILOT"):
        return Path(location)
    campaign = tmp_path_factory.mktemp("piloto-auxiliar")
    fixture = ROOT / "tests/evaluation_kg/test_parallel_campaign_resume.py"
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (ROOT / "tests/offline", ROOT / "src", ROOT))),
               FIXTURE_PILOT="1", PYTHON_DOTENV_DISABLED="1")
    child = subprocess.run([sys.executable, str(fixture), str(campaign)], env=env, timeout=100,
                           text=True, capture_output=True)
    assert child.returncode == 0, child.stderr + child.stdout[-5000:]
    return campaign


@pytest.fixture
def sample(synthetic_pilot, tmp_path):
    root = tmp_path / "campaign"
    copytree(synthetic_pilot, root)
    path, = root.glob(f"nano/baseline/results/*-dense-k15/{PILOT_ID}.json")
    record = read(path)
    plan = read(path.parent / "manifest.json")["inputs"][PILOT_ID]
    return root, path, record, plan


def validate_lot(root, result_path):
    from validar_piloto import validate_pilot

    frozen = read(root / "configuracao-nova.json")
    plan = read(result_path.parent / "manifest.json")["inputs"]
    chunks = {key: {"chunk_id": key, "input_origin": "memorial", "text": "Serviço-alvo: tubo de 40 mm"} for key in plan}
    gold = {key: {"chunk_id": key, "gold_items": entry["gold_items"]} for key, entry in plan.items()}
    return validate_pilot(root, frozen, chunks, gold)


def test_bloqueio_de_conexao_ipv4_e_ipv6():
    for family in (socket.AF_INET, socket.AF_INET6):
        address = ("198.51.100.1", 443) if family == socket.AF_INET else ("2001:db8::1", 443)
        with socket.socket(family, socket.SOCK_STREAM) as client:
            with pytest.raises(AssertionError, match="Conexão de rede bloqueada"):
                client.connect(address)


def test_treze_artefatos_identificados_diretamente_nos_blobs_git():
    checkout = os.environ.get("COSTLINK_DEFINITIVE_FIXTURE")
    if not checkout:
        pytest.skip("Checkout histórico necessário para verificação independente")
    checkout = Path(checkout)
    tag = subprocess.check_output(["git", "-C", str(checkout), "rev-parse",
                                   "avaliacao-definitiva-2026-12-25^{}"], text=True).strip()
    assert tag == DEFINITIVE_SOURCE and len(DEFINITIVE_INPUTS) == 13
    for filename, expected in DEFINITIVE_INPUTS.items():
        source = subprocess.check_output(["git", "-C", str(checkout), "show", f"{tag}:{filename}"])
        assert hashlib.sha256(source).hexdigest() == expected
        assert (checkout / filename).read_bytes() == source
    _, _, jobs = read_fixture(checkout)
    assert len(jobs) == 862 and len({job["project"] for job in jobs}) == 30


@pytest.mark.parametrize("field", ["justificativa", "referencias", "diagnostic_status"])
def test_gate_e_piloto_rejeitam_diagnostico_divergente_da_resposta(sample, field):
    root, path, record, plan = sample

    def change(trace):
        decision = trace["steps"][-1]["decision_audit"]
        assert decision["diagnostic"] == decision["structured_response"]["diagnostico"]
        if field == "justificativa":
            decision["diagnostic"]["justificativa"] = "Valor sintético diferente do corpo original"
        elif field == "referencias":
            decision["diagnostic"]["avaliacoes"][0]["referencias"] = [["100"]]
        else:
            decision["diagnostic_status"] = "incomplete_or_inconsistent"

    update_trace(root, path, record, change)
    assert current_result(path, PILOT_ID, plan) is None
    with pytest.raises(ValueError, match="evidência incompleta"):
        validate_lot(root, path)


def test_tokens_do_recibo_devem_coincidir_com_a_resposta_bruta(sample):
    root, path, record, plan = sample
    refs = validate_evidence(record, path, plan["condition"])
    receipt_path = root / next(iter(refs["attempts"].values()))
    receipt = read(receipt_path)
    raw = read(receipt_path.with_name(receipt_path.name.replace("-receipt", "-response")))
    assert receipt["usage"]["total_tokens"] == raw["usage"]["total_tokens"] == 35
    receipt["usage"]["total_tokens"] = 56
    write(receipt_path, receipt)
    assert current_result(path, PILOT_ID, plan) is None
    with pytest.raises(ValueError, match="evidência incompleta"):
        validate_lot(root, path)


@pytest.mark.parametrize("fault", ["sem_rastro", "desfecho_indeterminado", "configuracao_do_modelo", "outra_campanha"])
def test_piloto_rejeita_evidencia_ou_identidade_invalida(sample, fault):
    root, path, record, plan = sample
    refs = validate_evidence(record, path, plan["condition"])
    receipt_path = root / next(iter(refs["attempts"].values()))
    if fault == "sem_rastro":
        stage = read(root / refs["trace"])["steps"][-1]["decision_audit"]
        assert stage["interpreted_http_attempt_id"]
        update_trace(root, path, record, lambda trace: trace["steps"][-1].pop("decision_audit"))
    elif fault == "desfecho_indeterminado":
        unlinked = root / "nano/http/indeterminado"
        unlinked.mkdir()
        reservation = read(receipt_path.with_name(receipt_path.name.replace("-receipt", "-reservation")))
        write(unlinked / "0001-reservation.json", reservation)
    elif fault == "configuracao_do_modelo":
        manifest_path = path.parent / "manifest.json"
        manifest = read(manifest_path)
        manifest["settings"]["modelo"]["max_tokens"] += 1
        write(manifest_path, manifest)
    else:
        record["condition"]["campaign_id"] = "outra-execucao-sintetica"
        write(path, record)
    with pytest.raises(ValueError, match="evidência incompleta|Resultado físico indeterminado|Configuração divergente"):
        validate_lot(root, path)


def test_piloto_rejeita_resposta_concluida_sem_associacao(sample):
    root, path, record, plan = sample
    refs = validate_evidence(record, path, plan["condition"])
    receipt = root / next(iter(refs["attempts"].values()))
    scope = receipt.name.removesuffix("-receipt.json")
    for source in receipt.parent.glob(scope + "-*"):
        target = source.with_name("9999" + source.name[len(scope):])
        if source.name.endswith(("-reservation.json", "-send.json", "-received.json", "-receipt.json")):
            data = read(source)
            data["attempt_id"] = "tentativa-sintetica-sem-rastro"
            if "invocation" in data:
                data["invocation"][-1] += 1
            write(target, data)
        else:
            target.write_bytes(source.read_bytes())
    with pytest.raises(ValueError, match="Resposta concluída sem associação"):
        validate_lot(root, path)


@pytest.mark.parametrize("missing", ("request", "reservation", "send", "received", "response", "receipt"))
def test_perda_de_evidencia_com_envio_anterior_bloqueia_reenvio(experiment, missing):
    assert experiment.invoke().status_code == 200
    folder = experiment.tmp / "primary"
    (folder / f"0001-{missing}.json").unlink()
    with pytest.raises(experiment.executor.UnsafeResume, match="Reserva ausente|Integridade|desfecho incerto"):
        experiment.invoke()
    assert len(experiment.sends) == 1
    assert experiment.executor.reference.STOP.is_set()


def test_corpo_corrompido_da_falha_anterior_bloqueia_retentativa(experiment, monkeypatch):
    def temporary_failure(_transport, request):
        experiment.sends.append("503")
        return httpx.Response(503, request=request, json={"error": "indisponível"})

    def interruption(_seconds):
        raise InterruptedError("interrompido antes da próxima tentativa")

    with monkeypatch.context() as patch:
        patch.setattr(httpx.HTTPTransport, "handle_request", temporary_failure)
        patch.setattr(experiment.executor, "sleep", interruption)
        with pytest.raises(InterruptedError):
            experiment.invoke()
    folder = experiment.tmp / "primary"
    response = folder / "0001-response.json"
    response.write_bytes(response.read_bytes() + b" ")
    with pytest.raises(experiment.executor.UnsafeResume, match="Corpo da resposta divergente"):
        experiment.invoke()
    assert experiment.sends == ["503"]


def test_json_funcionalmente_incompativel_e_retentado_respeitando_teto(experiment, monkeypatch):
    def invalid_completion(_transport, request):
        experiment.sends.append("resposta 200 simulada")
        payload = experiment.provider_payload()
        payload["choices"][0]["message"]["content"] = '{"candidates":17}'
        payload["usage"]["cost"] = .001
        return httpx.Response(200, request=request, json=payload)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", invalid_completion)
    response = experiment.invoke()
    assert response.status_code == 502
    with pytest.raises(experiment.executor.UnsafeResume, match="Limite"):
        experiment.invoke()
    assert len(experiment.sends) == 4
    receipts = [read(p) for p in (experiment.tmp / "primary").glob("*-receipt.json")]
    assert {r["failure"] for r in receipts} == {"invalid_functional_schema"}
    assert {r["reported_cost_usd"] for r in receipts} == {.001}


def test_limite_quatro_em_tres_retomadas_com_respostas_tecnicas_incompletas(experiment, monkeypatch):
    def provider(_transport, request):
        experiment.sends.append(503)
        return httpx.Response(503, request=request, json={"error": "temporária"})

    def run_until_next_attempt(allowed):
        def sleep(_delay):
            if len(experiment.sends) >= allowed:
                raise InterruptedError("fim do processo simulado")
        with monkeypatch.context() as patch:
            patch.setattr(experiment.executor, "sleep", sleep)
            with pytest.raises(InterruptedError):
                experiment.invoke()

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", provider)
    for allowed in (1, 2, 3):
        run_until_next_attempt(allowed)
        assert len(experiment.sends) == allowed
    assert experiment.invoke().status_code == 503
    with pytest.raises(experiment.executor.UnsafeResume, match="Limite"):
        experiment.invoke()
    assert experiment.sends == [503] * 4
    assert len(list((experiment.tmp / "primary").glob("*-receipt.json"))) == 4


def test_a01_preserva_metodologia_e_medidas_complementares():
    from test_diagnosticos_e_metricas import load_aggregation
    module = load_aggregation()
    from agregar import consumption as historical

    values = [
        [{"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
          "completion_tokens_details": {"reasoning_tokens": 2}}, {}],
        [{"prompt_tokens": 7}],
        [],
        [{}],
    ]
    planned = []
    for calls, usage in zip(values, [(10, 5, 2, 15), (7, 0, 0, 7), None, None], strict=True):
        row = {"calls": len(calls), "calls_with_usage": int(usage is not None),
               "token_fields": dict(zip(module.extrair.TOKEN_FIELDS, usage)) if usage else None}
        planned.append(row | usage_detail([("etapa", reported_tokens(call)) for call in calls]))

    expected_total = (15 + 7) / 2  # apenas os dois serviços com telemetria disponível
    assert historical(planned)["total_tokens_media"] == expected_total == 11
    assert historical(planned)["chamadas_media"] == 1.5
    actual = consumption(planned)
    assert actual["chamadas_media"] == 1.5
    assert actual["chamadas_media_por_servico_planejado"] == 1.0
    assert actual["total_tokens_media"] == 11
    assert actual["total_tokens_total"] == 22
    assert actual["total_tokens_media_casos_completos"] == 0
    assert actual["total_tokens_soma_observada"] == 15
    assert actual["total_tokens_total_cobertura_integral"] is None
    assert actual["total_tokens_cobertura"] == 1 / 4


def test_preflight_bloqueia_segundo_executor_no_mesmo_diretorio(experiment):
    import fcntl
    work = experiment.tmp / "locked"
    work.mkdir()
    path = ROOT / "analises/refinamento-pipeline-30-obras-20261128/executar_independente.py"
    with (work / "campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        completed = subprocess.run([sys.executable, str(path), "--new-campaign", "--preflight", "--work-dir",
                                    str(work), "--definitive-fixture", str(work)],
                                   text=True, capture_output=True, timeout=30)
    assert completed.returncode != 0 and "BlockingIOError" in completed.stderr
    assert sorted(p.name for p in work.iterdir()) == ["campaign.lock"]


def test_omissao_ou_alteracao_do_modo_preserva_escopo_do_piloto(experiment, monkeypatch):
    module = experiment.executor
    root = experiment.tmp / "campaign"
    registered = read(module.REGISTER)
    settings = registered["configuracao"]
    identifiers = [PILOT_ID, "indep-parnaiba-joaz-rabelo-quant-hidro-af-16", "fora-dos-dois-servicos"]
    jobs = [{"chunk": {"chunk_id": item}} for item in identifiers]
    frozen = {"campaign_id": "fixture", "diagnostic_profile": APPROVED_PROFILE,
              "inputs": {"avaliacao/REGISTRO-AVALIACAO-INDEPENDENTE.json": "fixture"},
              "controlled_batch_proposal": [{"service_id": item} for item in identifiers[:2]]}
    def freeze(*_):
        if not (root / "configuracao-nova.json").exists():
            write(root / "configuracao-nova.json", frozen)
        return registered, jobs, {}, frozen
    monkeypatch.setattr(module, "freeze_new_campaign", freeze)
    monkeypatch.setattr(module, "validate_service_inputs", lambda *args: None)
    monkeypatch.setattr(module, "create_plans", lambda *args: (jobs, {}, {}))
    monkeypatch.setattr(module, "guard_persistence", lambda: None)
    monkeypatch.setattr(module, "finalize", lambda *args: None)
    monkeypatch.setattr(module, "disk_usage", lambda _: SimpleNamespace(free=100 * 1024**3))
    observed = []
    monkeypatch.setattr(module, "run_parallel", lambda rows, *args: observed.append((len(rows), module.FROZEN_DIAGNOSTIC_PROFILE)))
    arguments = ["executor", "--new-campaign", "--work-dir", str(root), "--definitive-fixture", str(root),
                 "--budget-usd", "1", "--min-free-gib", "1", "--parallel-models"]
    monkeypatch.setattr(sys, "argv", arguments + ["--controlled-batch"])
    module.main()
    assert read(root / "escopo-atual.json")["planned_results"] == 160
    stamp = (root / "escopo-atual.json").read_bytes()
    for new_launch in (arguments, arguments + ["--full-campaign"]):
        monkeypatch.setattr(sys, "argv", new_launch)
        with pytest.raises(ValueError, match="Escopo"):
            module.main()
    monkeypatch.setattr(sys, "argv", arguments + ["--controlled-batch"])
    module.main()
    assert observed == [(2, APPROVED_PROFILE), (2, APPROVED_PROFILE)]
    assert stamp == (root / "escopo-atual.json").read_bytes()


def test_piso_financeiro_impede_criar_processos_quando_o_saldo_e_insuficiente(experiment, monkeypatch):
    module = experiment.executor
    monkeypatch.setattr(module, "MIN_CREDIT_USD", 1.10)
    monkeypatch.setattr(module, "available_credit", lambda: 1.09)
    monkeypatch.setattr(module, "configure", lambda *args: pytest.fail("uma fila foi admitida sem saldo"))
    assert module.run_parallel([], {}, {}, 1) is None
    assert module.reference.STOP.is_set()
    launch, = read(experiment.tmp / "lancamentos.json")
    assert launch["saldo_usd"] == 1.09 and launch["reserva_usd"] == 1.10


def test_nova_rodada_usa_capacidade_da_execucao_anterior(experiment, monkeypatch):
    module = experiment.executor
    monkeypatch.setattr(module, "FULL_OPERATION", FULL_CAMPAIGN_OPERATION)
    assert {
        model: module.batch_layout(model) for model in ("gemini", "nano", "qwen", "inkling")
    } == {"gemini": (0, 30), "nano": (0, 20), "qwen": (0, 30), "inkling": (0, 20)}
    module.record_launch(0, 4.0, 1, True)
    launch, = read(experiment.tmp / "lancamentos.json")
    assert launch["model_workers"] == {"gemini": 20, "nano": 16, "qwen": 20, "inkling": 16}
    assert launch["retry_generation_rounds"] is True


def test_margem_de_armazenamento_exige_volume_adicional_montado(experiment, monkeypatch):
    module = experiment.executor
    volume = Path("/mnt/c")
    free = {module.WORK: 50, volume: 7}
    monkeypatch.setattr(module, "MIN_FREE_BYTES", 8)
    monkeypatch.setattr(module, "STORAGE_VOLUME", volume)
    monkeypatch.setattr(module, "disk_usage", lambda path: SimpleNamespace(free=free[path]))
    monkeypatch.setattr(module.os.path, "ismount", lambda path: path == volume)
    assert not module.storage_available()
    free[volume] = 8
    assert module.storage_available()
    monkeypatch.setattr(module.os.path, "ismount", lambda path: False)
    assert not module.storage_available()
