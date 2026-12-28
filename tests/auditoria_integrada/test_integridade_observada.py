"""Inject semantic inconsistencies into copies of the published synthetic evidence."""

from contextlib import contextmanager
import gzip
import json
import os
from pathlib import Path
from shutil import copytree

import pytest

from evaluation_kg.benchmark_artifacts import current_result, digest_file
from evaluation_kg.campaign_integrity import validate_evidence


@pytest.fixture
def case(tmp_path):
    path = os.environ.get("COSTLINK_AUDIT_FIXTURE")
    if not path:
        pytest.skip("Aponte COSTLINK_AUDIT_FIXTURE para a execução simulada completa interrupcao-baseline/execucao")
    root = tmp_path / "fixture"
    copytree(Path(path), root)
    result_path, = root.glob("qwen/chain-kg/results/*k15/servico-integracao-sintetico.json")
    result = read(result_path)
    trace_path = root / result["trace"]["campaign_relative_path"]
    plan = read(result_path.parent / "manifest.json")["inputs"][result["chunk_id"]]
    return root, result_path, result, trace_path, plan


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


@contextmanager
def edit_trace(case):
    _, result_path, result, trace_path, _ = case
    trace = read(trace_path)
    yield trace
    write(trace_path, trace)
    result["trace"]["sha256"] = digest_file(trace_path)
    write(result_path, result)


@contextmanager
def edit_journal(case):
    root = case[0]
    with edit_trace(case) as trace:
        evidence = trace["retrieval_evidence"]
        journal = root / "retrieval-audit" / evidence["events"]
        with gzip.open(journal, "rt", encoding="utf-8") as stream:
            events = [json.loads(line) for line in stream]
        yield events
        with gzip.open(journal, "wt", encoding="utf-8") as stream:
            for event in events:
                stream.write(json.dumps(event, ensure_ascii=False) + "\n")
        evidence["sha256"] = digest_file(journal)
        evidence["event_count"] = len(events)


def check(case):
    _, path, result, _, plan = case
    return current_result(path, result["chunk_id"], plan) is not None


def test_controle_exemplo_integro(case):
    assert check(case)


def test_decisao_intermediaria_ausente_e_detectada(case):
    with edit_trace(case) as trace:
        step = next(x for x in trace["steps"] if x["step"] == "classification_sinapi_class")
        step.pop("decision_audit")
    assert not check(case)


def test_etapa_intermediaria_ausente_inteira_e_detectada(case):
    with edit_trace(case) as trace:
        trace["steps"].pop(0)
        for index, step in enumerate(trace["steps"]):
            step["index"] = index
    assert not check(case)


def test_consulta_sem_corpo_de_resposta_e_detectada(case):
    with edit_journal(case) as events:
        query = next(e for e in events if e["type"] == "sparql_query" and e["row_count"])
        query["response"] = None
    assert not check(case)


def test_ramo_sem_eventos_de_recuperacao_e_detectado(case):
    with edit_journal(case) as events:
        assert any(e["type"] == "branch_formed" for e in events)
        events[:] = [e for e in events if not (e["scope"].get("k") == 15 and e["type"] in {
            "branch_retrieval", "candidate_search", "candidate_cut", "component_expansion",
            "final_model_candidates", "sparql_query", "sparql_logical",
        })]
    assert not check(case)


def test_lista_do_resultado_divergente_e_detectada(case):
    _, result_path, result, _, _ = case
    pools = result["pipeline_result"][0]["candidates"]
    assert len(pools) == 2
    pools.reverse()
    write(result_path, result)
    assert not check(case)


def test_lista_do_diario_divergente_e_detectada(case):
    with edit_journal(case) as events:
        rendered = next(e for e in events if e["type"] == "final_model_candidates" and e["scope"]["k"] == 15)
        rendered["rendered_candidates"] = "dados diferentes no diário de teste"
    assert not check(case)


def test_codigo_fora_da_lista_e_detectado(case):
    _, result_path, result, _, _ = case
    result["pipeline_result"][0]["disambiguation"]["candidates"][0]["code"] = "fora-da-lista"
    write(result_path, result)
    assert not check(case)


def test_identificacao_do_limite_incompativel_e_detectada(case):
    with edit_trace(case) as trace:
        trace["metadata"]["limit_candidates"] = 20
    assert not check(case)


def test_corpo_associado_a_outra_chamada_e_detectado(case):
    with edit_trace(case) as trace:
        trace["steps"][0]["decision_audit"]["http_attempts"][0]["attempt_id"] = "outra-tentativa"
    assert not check(case)


def test_decisor_sem_resposta_interpretada_e_detectado(case):
    with edit_trace(case) as trace:
        final = next(s for s in trace["steps"] if s["step"] == "global_disambiguation")
        final["decision_audit"].pop("interpreted_http_attempt_id")
    assert not check(case)


def test_chamada_interpretada_com_etapa_errada_e_detectada(case):
    root, result_path, result, _, _ = case
    refs = validate_evidence(result, result_path, result["condition"])
    path = root / next(iter(refs["attempts"].values()))
    receipt = read(path)
    receipt["stage"] = "etapa-divergente-sintetica"
    write(path, receipt)
    assert not check(case)


def test_recibo_ausente_e_detectado(case):
    root, result_path, result, _, _ = case
    refs = validate_evidence(result, result_path, result["condition"])
    (root / next(iter(refs["attempts"].values()))).unlink()
    assert not check(case)


def test_corpo_da_resposta_corrompido_e_detectado(case):
    root, result_path, result, _, _ = case
    refs = validate_evidence(result, result_path, result["condition"])
    receipt = root / next(iter(refs["attempts"].values()))
    raw_response = receipt.with_name(receipt.name.replace("-receipt", "-response"))
    raw_response.write_bytes(raw_response.read_bytes() + b" ")
    assert not check(case)


def test_rastro_corrompido_e_detectado(case):
    trace = case[3]
    trace.write_bytes(trace.read_bytes() + b" ")
    assert not check(case)


def test_diario_sem_evento_final_e_detectado(case):
    with edit_journal(case) as events:
        assert events[-1]["type"] == "end"
        events.pop()
    assert not check(case)


def test_objeto_referenciado_ausente_e_detectado(case):
    root, _, _, trace_path, _ = case
    ref = read(trace_path)["retrieval_evidence"]
    with gzip.open(root / "retrieval-audit" / ref["events"], "rt", encoding="utf-8") as stream:
        response = next(e["response"] for e in map(json.loads, stream)
                        if e["type"] == "sparql_query" and e["response"])
    (root / "retrieval-audit" / response["path"]).unlink()
    assert not check(case)


def test_decisao_validada_diferente_do_resultado_e_detectada(case):
    _, path, result, _, _ = case
    item = result["pipeline_result"][0]
    assert len(item["candidates"]) == 2
    item["disambiguation"]["candidates"][0]["code"] = item["candidates"][1]["codigo_sinapi"]
    write(path, result)
    assert not check(case)


def test_indicacao_intermediaria_diferente_da_resposta_arquivada_e_detectada(case):
    with edit_trace(case) as trace:
        step = trace["steps"][0]
        step["decision_audit"]["structured_response"]["classes"][0]["codigo"] = "PISO"
        step["decision_audit"]["selection"]["indicated"] = [["PISO"]]
    assert not check(case)


def test_resultado_intermediario_persistido_divergente_e_detectado(case):
    _, path, result, _, _ = case
    result["pipeline_result"][0]["sinapi_classification"]["classes"][0]["codigo"] = "PISO"
    write(path, result)
    assert not check(case)


def test_atributo_empregado_divergente_do_ramo_e_detectado(case):
    _, path, result, _, _ = case
    result["pipeline_result"][0]["component_branches"][0]["attributes"] = {"DIAMETRO": "100 MM"}
    write(path, result)
    assert not check(case)
