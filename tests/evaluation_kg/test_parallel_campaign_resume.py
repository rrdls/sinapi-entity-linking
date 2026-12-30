"""Exercise the real four-process executor with an offline, restartable fixture."""

from itertools import count
from copy import deepcopy
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from threading import Barrier, get_ident
from time import monotonic, sleep

import httpx
import pytest
import requests
from jsonschema import Draft202012Validator
from qdrant_client import QdrantClient, models

from chain_kg import pipeline as kg
from decision_audit import APPROVED_PROFILE, FINAL_JUSTIFICATION_INSTRUCTION
from evaluation_kg.benchmark_artifacts import atomic_json, digest_file
from evaluation_kg.campaign_integrity import wire_text
from semantic_baseline.pipeline import _candidate_from_document, _class_filter_options
from sinapi import qdrant_simple
from test_decision_audit import CHOICE, DIAGNOSTIC
from test_qdrant_retrieval_modes import Dense, Lexical
from test_retrieval_audit import binding, composition, response


ROOT = Path(__file__).resolve().parents[2]
EXECUTOR_DIRECTORY = ROOT / "analises/refinamento-pipeline-30-obras-20261128"
CAMPAIGN = "four-process-offline-fixture"
SERVICE = "servico-integracao-sintetico"
CONDITION_TO_INTERRUPT = {
    "kg": ("chain-kg", 10),
    "baseline": ("hybrid", 5),
}
EXPECTED_BEFORE = {"kg": {"physical": 40, "results": 4, "recovered": 36},
                   "baseline": {"physical": 44, "results": 20, "recovered": 4}}


def executor_module():
    if str(EXECUTOR_DIRECTORY) not in sys.path:
        sys.path.insert(0, str(EXECUTOR_DIRECTORY))
    import executar_independente
    return executar_independente


def fixture_retrieval(executor, settings):
    client = QdrantClient(":memory:")
    lexical = Lexical()
    qdrant_simple.QdrantClient = lambda **kwargs: client
    qdrant_simple.FastEmbedSparse = lambda **kwargs: lexical
    index = qdrant_simple.QdrantSinapi(
        dense_provider="fixture", dense_model="fixture", dense_size=2, dense_embeddings=Dense(),
    )
    index.create_collection()
    client.upsert("sinapi", [
        models.PointStruct(
            id=position,
            vector={"dense": [1.0, 0.0], "sparse": models.SparseVector(indices=[7], values=[1.0])},
            payload={"page_content": f"PEÇA SINTÉTICA {code}",
                     "metadata": {"codigo_sinapi": code, "classe_sinapi": "INHI"}},
        ) for position, code in enumerate(("123", "456"), start=1)
    ])
    index.instrument_embeddings(cache_size=4)

    def retrieve(text, method, k):
        docs = index.similarity_search(text.strip(), k=k, mode=method, deduplicate=True,
                                       metadata_any_filters=_class_filter_options(["INHI"]))
        return [_candidate_from_document(doc, rank=rank) for rank, doc in enumerate(docs, start=1)]

    opts = [{"classe": "INHI", "grupo_funcional_id": "G1", "grupo_funcional_label": "Água",
             "caderno": "B1", "componente": "TUBO"}]
    kg._functional_groups_for_classes = lambda *args: opts
    kg._caderno_entries_for_functional_groups = lambda *args: opts
    kg._component_entries_for_functional_groups = lambda *args: opts
    kg._format_caderno_entries_with_scopes = lambda *args: "B1 | classe=INHI | grupo=G1"
    kg._build_attribute_resolution_example = lambda **kwargs: "Exemplo sintético."
    classes = {code: f"Classe sintética {code}" for code in settings["classes"]}
    kg.GraphDBKGStore.list_sinapi_classes = lambda *args: classes
    kg.GraphDBKGStore.require_sinapi_classes = kg.GraphDBKGStore.list_sinapi_classes
    kg.GraphDBKGStore.get_component_attribute_combinations = lambda *args, **kwargs: [{"DIAMETRO": "40 MM"}]

    def sparql(_session, endpoint, *, data, **kwargs):
        if "SELECT DISTINCT ?componentLabel" in data["query"]:
            return response([{"componentLabel": binding("TUBO")}])
        return response([composition("123", "a", "TUBO", "40 MM", 1),
                         composition("456", "b", "TUBO", "40 MM", 0)])

    requests.Session.post = sparql
    executor.retrieve_with_retry = retrieve


def mock_endpoint(executor, slug):
    def diagnostic(refs):
        return {**DIAGNOSTIC, "avaliacoes": [dict(DIAGNOSTIC["avaliacoes"][0], referencias=[refs])]}

    group_fields = {"grupo_funcional_label": "Água", "rationale": None}
    decisions = {
        "SinapiClassClassificationResult": {
            "classes": [{"codigo": "INHI", "trecho": "tubo", "descricao": "Instalações", "rationale": None}], "diagnostico": diagnostic(["INHI"]),
        },
        "FunctionalGroupClassificationResult": {
            "groups": [{"classe": "INHI", "grupo_funcional_id": "G1", "trecho": "tubo", **group_fields}], "group": None,
            "diagnostico": diagnostic(["INHI", "G1"]),
        },
        "CadernoClassificationResult": {
            "items": [{"caderno": "B1", "classe": "INHI", "grupo_funcional_id": "G1", "trecho": "tubo", **group_fields}],
            "diagnostico": diagnostic(["B1", "G1"]),
        },
        "ClassComponentResolutionResult": {
            "component_candidates": [{"caderno": "B1", "componente": "TUBO", "grupo_funcional_id": "G1", **group_fields}],
            "diagnostico": diagnostic(["B1", "TUBO", "G1"]),
        },
        "AttributeResolutionResult": {
            "attributes": [{"name": "DIAMETRO", "value": "40 MM"}], "rationale": None,
            "diagnostico": {"indicacoes": [{"atributo": "DIAMETRO", "valor": "40 MM", "trecho": "40 mm",
                                           "origem": "servico_alvo", "normalizacao_considerada": None}],
                            "caracteristicas_sem_par_admissivel": []},
        },
    }
    sends = executor.WORK / "envios-simulados" / f"{slug}.jsonl"
    sends.parent.mkdir(exist_ok=True)
    order = count(1 + (len(sends.read_text().splitlines()) if sends.exists() else 0))
    services = int(os.environ.get("FIXTURE_SERVICES", "1"))
    barrier = Barrier(services) if services > 1 else None

    def wire(_transport, request):
        body = json.loads(request.content)
        format_schema = body["response_format"]["json_schema"]
        stage = format_schema["name"]
        if barrier is not None and stage == "SinapiClassClassificationResult":
            barrier.wait(timeout=45)
        if stage in {"DisambiguationResultTop1", "BaselineRerankResultTop1"}:
            content = {"candidates": [CHOICE], "diagnostico": DIAGNOSTIC}
            if os.environ.get("FIXTURE_PILOT"):
                text = json.dumps(body["messages"], ensure_ascii=False)
                if slug == "qwen" and stage == "BaselineRerankResultTop1" and "tubo de 40 mm" in text:
                    content["candidates"] = [dict(CHOICE, code="987654")]
                if slug == "gemini" and stage == "DisambiguationResultTop1":
                    content["candidates"] = []
        else:
            content = decisions[stage]
            if os.environ.get("FIXTURE_PILOT") and slug == "inkling" and stage == "SinapiClassClassificationResult":
                content = dict(content, classes=[])
        if os.environ.get("FIXTURE_APPROVED_PROMPTS"):
            content = deepcopy(content)
            content.pop("diagnostico")
            fields = format_schema["schema"]["properties"]
            text = wire_text(body)
            if stage in {"DisambiguationResultTop1", "BaselineRerankResultTop1"}:
                assert FINAL_JUSTIFICATION_INSTRUCTION in text
                assert set(fields) == {"candidates", "justificativa_geral"}
                content["justificativa_geral"] = "A evidência aponta para um tubo compatível."
            elif stage == "AttributeResolutionResult":
                assert set(fields) == {"attributes", "rationale"}
                assert "REGISTRO DIAGNÓSTICO" not in text
            else:
                assert "Em motivo_da_escolha" in text and "Em rationale" not in text
                assert set(fields["diagnostico"]["properties"]) == {
                    "motivo_da_selecao_vazia", "informacoes_ausentes", "motivos_de_nao_selecao",
                }
                indications = [item for key in ("classes", "groups", "items", "component_candidates")
                               for item in content.get(key, [])]
                for item in indications:
                    del item["rationale"]
                    item["motivo_da_escolha"] = "A descrição menciona um tubo."
                content["diagnostico"] = {
                    "motivo_da_selecao_vazia": None if indications else "Faltam características para selecionar.",
                    "informacoes_ausentes": [], "motivos_de_nao_selecao": [],
                }
        if not (content.get("candidates") and content["candidates"][0]["code"] == "987654"):
            Draft202012Validator(body["response_format"]["json_schema"]["schema"]).validate(content)
        gen_id = f"simulado-{slug}-{next(order):03d}"
        with sends.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"response_id": gen_id, "stage": stage, "model": body["model"],
                                     "worker_thread": get_ident()}) + "\n")
        return httpx.Response(200, request=request, json={
            "id": gen_id, "object": "chat.completion", "created": 1, "provider": "simulado",
            "model": body["model"], "choices": [{"index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": json.dumps(content, ensure_ascii=False)}}],
            "usage": {"prompt_tokens": 23, "completion_tokens": 12, "total_tokens": 35, "cost": 0},
        })

    httpx.HTTPTransport.handle_request = wire


def start_fixture_worker(work, budget, settings, plans, new, endpoint, collection, campaign_id, min_free_bytes,
                         diagnostic_profile=None, full_operation=None, storage_volume=None):
    executor = executor_module()
    executor.parallel_worker_start(work, budget, settings, plans, new, endpoint, collection,
                                   campaign_id, min_free_bytes, diagnostic_profile, full_operation, storage_volume)
    fixture_retrieval(executor, settings)
    # Resolve the effective model inside the worker after native configure() has established it.
    native_run_batch = executor.run_batch

    def run_batch(slug, start, settings, plans, workers, budget):
        mock_endpoint(executor, slug)
        if stop_at := os.environ.get("FIXTURE_INTERRUPT"):
            target_method, target_k = CONDITION_TO_INTERRUPT[stop_at]
            runner = executor.reference.chain if target_method == "chain-kg" else executor.reference.baseline
            native_save = runner.save_result

            def save(model_key, identifier, result, experiment, project):
                if (experiment.endswith(f"-{target_method}-k{target_k}")
                        and identifier == SERVICE and result["status"] == "success"):
                    marker = work / "barreira" / f"{slug}.json"
                    atomic_json(marker, {"pid": os.getpid(), "model": slug, "method": target_method,
                                         "k": target_k, "trace": result["trace"]["campaign_relative_path"]})
                    # The parent terminates the whole process group after all four workers arrive here.
                    while True:
                        sleep(1)
                native_save(model_key, identifier, result, experiment, project)

            runner.save_result = save
        return native_run_batch(slug, start, settings, plans, workers, budget)

    executor.run_batch = run_batch


def run_fixture(work):
    import multiprocessing

    if multiprocessing.get_start_method(allow_none=True) not in (None, "spawn"):
        raise RuntimeError("A fixture deve reproduzir a inicialização spawn do executor")
    os.environ.update(OPENROUTER_API_KEY="fixture-offline", PYTHON_DOTENV_DISABLED="1")
    executor = executor_module()
    executor.WORK = work
    executor.CAMPAIGN_ID = CAMPAIGN
    executor.NEW_CAMPAIGN = True
    executor.AUTHORIZED_USD = 2.0
    executor.reference.ENDPOINT = "http://graph.fixture/repositories/case"
    settings = json.loads(executor.REGISTER.read_text())["configuracao"]
    pilot = bool(os.environ.get("FIXTURE_PILOT"))
    if pilot:
        sys.path.insert(0, str(ROOT / "scripts"))
        from validar_piloto import PILOT_SERVICES, validate_pilot
    services = int(os.environ.get("FIXTURE_SERVICES", "1"))
    identifiers = sorted(PILOT_SERVICES) if pilot else [SERVICE, *(f"{SERVICE}-{i}" for i in range(2, services + 1))]
    rows = [{
        "chunk": {"chunk_id": identifier, "input_origin": "memorial", "text": "Serviço-alvo: tubo de 40 mm"},
        "gold": {"chunk_id": identifier, "gold_items": [{"gold_disambiguation": [{"code": "123"}]}]},
        "project": "obra-sintetica", "region": "sintetica",
    } for identifier in identifiers]
    frozen = {
        "campaign_id": CAMPAIGN, "fixture": True,
        "inputs": {"avaliacao/REGISTRO-AVALIACAO-INDEPENDENTE.json": digest_file(executor.REGISTER)},
        "settings": settings,
        "conditions": [dict(model_slug=model, model_key=settings["modelos"][model]["model_key"], k=k, method=method)
                       for model in settings["modelos"] for k in settings["k"] for method in settings["metodos"]],
        "controlled_batch_proposal": [{"service_id": identifier} for identifier in identifiers],
    }
    if os.environ.get("FIXTURE_APPROVED_PROMPTS"):
        frozen["diagnostic_profile"] = APPROVED_PROFILE
    executor.FROZEN_DIAGNOSTIC_PROFILE = frozen.get("diagnostic_profile")
    atomic_json(work / "configuracao-nova.json", frozen)
    plans = {slug: executor.create_plans(rows, slug, model, settings, {})
             for slug, model in settings["modelos"].items()}
    executor.available_credit = lambda: 5.0
    executor.parallel_worker_start = start_fixture_worker
    executor.run_parallel(rows, settings, plans, workers=int(os.environ.get("FIXTURE_WORKERS", "1")))
    if pilot:
        chunks = {row["chunk"]["chunk_id"]: row["chunk"] for row in rows}
        gold = {row["gold"]["chunk_id"]: row["gold"] for row in rows}
        report = validate_pilot(work, frozen, chunks, gold)
        atomic_json(work / "estado-piloto.json", json.loads(json.dumps(report, default=str)))
        return
    attempts = {}
    status = {}
    for slug, model in settings["modelos"].items():
        executor.configure(slug, model, settings)
        status[slug] = dict(executor.observe(rows, plans[slug][2], evidence_out=attempts))
    from evaluation_kg.campaign_integrity import receipt_inventory
    physical = list(receipt_inventory(work, CAMPAIGN, attempts))
    atomic_json(work / "verificacao-final.json", {"results": status, "physical_attempts": len(physical),
                                                "linked_attempts": sum(p[2] for p in physical)})


def results_at(work):
    return {p.relative_to(work).as_posix(): digest_file(p)
            for p in work.glob(f"*/*/results/*/{SERVICE}.json")}


def receipts_at(work):
    return {p.relative_to(work).as_posix(): digest_file(p)
            for p in work.glob("*/http/*/*-*.json")}


@pytest.mark.parametrize("stop_at", ["kg", "baseline"])
@pytest.mark.parametrize("approved_prompts", [False, True])
def test_four_model_processes_resume_without_duplicate_requests(tmp_path, stop_at, approved_prompts):
    work = tmp_path / "execucao"
    work.mkdir()
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (
        str(ROOT / "tests/offline"), str(ROOT / "src"), str(ROOT), env.get("PYTHONPATH"),
    )))
    env["PYTHON_DOTENV_DISABLED"] = "1"
    env["FIXTURE_INTERRUPT"] = stop_at
    if approved_prompts:
        env["FIXTURE_APPROVED_PROMPTS"] = "1"
    command = [sys.executable, str(Path(__file__).resolve()), str(work)]
    interruption_stdout = tmp_path / "interrupcao.log"
    with interruption_stdout.open("w") as stream:
        proc = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        try:
            deadline = monotonic() + 40
            while len(list((work / "barreira").glob("*.json"))) < 4 and proc.poll() is None:
                if monotonic() > deadline:
                    pytest.fail(interruption_stdout.read_text())
                sleep(0.1)
            barrier = [json.loads(p.read_text()) for p in (work / "barreira").glob("*.json")]
            assert len({p["pid"] for p in barrier}) == 4, interruption_stdout.read_text()
            assert {p["model"] for p in barrier} == {"gemini", "qwen", "nano", "inkling"}
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=10)
    assert proc.returncode == -signal.SIGKILL
    prior_results = results_at(work)
    prior_receipts = receipts_at(work)
    prior_traces = {p.relative_to(work).as_posix(): digest_file(p)
                    for p in work.glob(f"*/*/traces/*/{SERVICE}.json")}
    expected = EXPECTED_BEFORE[stop_at]
    assert len(prior_results) == expected["results"]
    assert sum(name.endswith("-receipt.json") for name in prior_receipts) == expected["physical"]
    env.pop("FIXTURE_INTERRUPT")
    resumed_stdout = tmp_path / "retomada.log"
    with resumed_stdout.open("w") as stream:
        resumed = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, env=env, timeout=60)
    assert resumed.returncode == 0, resumed_stdout.read_text()
    final = json.loads((work / "verificacao-final.json").read_text())
    assert final["results"] == {model: {"success": 20} for model in ("gemini", "qwen", "nano", "inkling")}
    assert final["physical_attempts"] == final["linked_attempts"] == 100
    assert prior_results.items() <= results_at(work).items()
    assert prior_receipts.items() <= receipts_at(work).items()
    archived_traces = {}
    for name, digest in prior_traces.items():
        current = work / name
        if digest_file(current) != digest:
            archived = current.with_name(f"{current.name}.{digest}.retomada")
            assert digest_file(archived) == digest
            archived_traces[archived.relative_to(work).as_posix()] = digest
    assert len(archived_traces) == (16 if stop_at == "kg" else 4)
    recovered = [json.loads(line) for p in work.glob("*/http/*/reuses.jsonl") for line in p.read_text().splitlines()]
    assert len({r["attempt_id"] for r in recovered}) == len(recovered) == expected["recovered"]
    actual_sends = [json.loads(line) for p in (work / "envios-simulados").glob("*.jsonl")
                    for line in p.read_text().splitlines()]
    expected_ids = {s["response_id"] for s in actual_sends}
    assert len(expected_ids) == len(actual_sends) == 100
    receipts = [json.loads(p.read_text()) for p in work.glob("*/http/*/*-receipt.json")]
    assert {r["response_id"] for r in receipts} == expected_ids
    assert len({(p.parents[2].name, p.parent.name, json.dumps(json.loads(p.read_text())["invocation"]))
                for p in work.glob("*/http/*/*-reservation.json")}) == 100
    atomic_json(tmp_path / "resultado-verificacao.json", {
        "interruption": stop_at, "simultaneous_workers": barrier,
        "physical_before": expected["physical"], "results_before": len(prior_results),
        "responses_recovered": len(recovered), "unique_mock_sends": len(actual_sends),
        "paid_calls": 0, "preserved_records": prior_results | prior_receipts,
        "preserved_traces": prior_traces, "archived_traces": archived_traces, **final,
    })


@pytest.mark.parametrize("approved_prompts", [False, True])
def test_pilot_validates_160_and_rejects_missing_duplicate_and_inconsistent_evidence(tmp_path, monkeypatch, approved_prompts):
    work = tmp_path / "piloto"
    work.mkdir()
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (
        str(ROOT / "tests/offline"), str(ROOT / "src"), str(ROOT), env.get("PYTHONPATH"),
    )))
    env["FIXTURE_PILOT"] = "1"
    if approved_prompts:
        env["FIXTURE_APPROVED_PROMPTS"] = "1"
    env["PYTHON_DOTENV_DISABLED"] = "1"
    completed = subprocess.run([sys.executable, str(Path(__file__).resolve()), str(work)],
                               env=env, capture_output=True, text=True, timeout=90)
    assert completed.returncode == 0, completed.stderr + completed.stdout[-6000:]
    report = json.loads((work / "estado-piloto.json").read_bytes())
    assert report["piloto_completo"] and report["results"] == 160 and report["conditions"] == 80
    assert report["results_by_method"] == {"chain-kg": 40, "dense": 40, "sparse": 40, "hybrid": 40}
    assert report["physical_usage"]["counts"]["physical_attempts"] == 182
    assert {row["empty_reason"]: row["n"] for row in report["outcomes"] if row["status"] == "empty"} == {
        "sem_candidatos": 10, "selecao_vazia": 10,
    }
    assert sum(row["n"] for row in report["outcomes"] if row["status"] == "invalid_output") == 30
    assert len(list(work.glob("qwen/http/baseline-*/*-receipt.json"))) == 30
    assert all(row["total_tokens_media"] == (210 if row["method"] == "chain-kg" and row["model"] != "inkling" else 35)
               for row in report["attributed_usage"])
    if approved_prompts:
        assert not any(row["stage"] == "attribute_resolution" for row in report["diagnostics"])
        assert all(row["formal_coverage"] == 1 for row in report["diagnostics"])
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    from validar_piloto import validate_pilot

    frozen = json.loads((work / "configuracao-nova.json").read_bytes())
    path = next(work.glob("qwen/baseline/results/*k15/ind-lins*.json"))
    folder = path.parent
    manifest = json.loads((folder / "manifest.json").read_bytes())
    chunks = {key: {"chunk_id": key, "input_origin": "memorial", "text": "Serviço-alvo: tubo de 40 mm"}
              for key in manifest["inputs"]}
    gold = {key: {"chunk_id": key, "gold_items": row["gold_items"]} for key, row in manifest["inputs"].items()}
    raw = path.read_bytes()
    path.unlink()
    with pytest.raises(ValueError, match="Manifesto ou serviços divergentes"):
        validate_pilot(work, frozen, chunks, gold)
    path.write_bytes(raw)
    (folder.parent / ("copia-" + folder.name)).mkdir()
    with pytest.raises(ValueError, match="Condição ausente ou duplicada"):
        validate_pilot(work, frozen, chunks, gold)
    (folder.parent / ("copia-" + folder.name)).rmdir()
    altered = json.loads(raw)
    altered["condition"]["k"] = 10
    atomic_json(path, altered)
    with pytest.raises(ValueError, match="evidência incompleta"):
        validate_pilot(work, frozen, chunks, gold)
    path.write_bytes(raw)
    trace = work / altered["trace"]["campaign_relative_path"]
    trace.unlink()
    with pytest.raises(ValueError, match="evidência incompleta"):
        validate_pilot(work, frozen, chunks, gold)


if __name__ == "__main__":
    run_fixture(Path(sys.argv[1]))
