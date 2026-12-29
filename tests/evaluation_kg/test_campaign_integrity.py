import json
from itertools import product
from pathlib import Path
from shutil import copytree
from threading import Event
from types import SimpleNamespace

import httpx
import pytest
from langchain_openai import ChatOpenAI
from qdrant_client import QdrantClient, models

from evaluation_kg.benchmark_artifacts import atomic_json, current_result, plan_inputs
from evaluation_kg.campaign_consumption import usage_detail
from evaluation_kg.campaign_freeze import LIMITS, METHODS, freeze_execution
from evaluation_kg.campaign_integrity import baseline_retrieval, validate_evidence
from scripts.apurar_nova_campanha import aggregate, export_case, individual
from semantic_baseline import benchmark_runner as runner, pipeline as baseline
from src.retrieval_audit import audit_run
from test_decision_audit import CHOICE, DIAGNOSTIC
from test_independent_transport import load_executor
from test_qdrant_retrieval_modes import Dense, Lexical
from sinapi import qdrant_simple


@pytest.mark.parametrize("change", [None, "two_successes", "missing_http", "different_wire", "other_k"])
def test_baseline_qdrant_validates_retry_and_its_successful_response(tmp_path, change):
    with audit_run(tmp_path) as audit:
        def object_record(payload):
            return audit.content(json.dumps(payload).encode(), "fixture")

        empty = object_record([])
        request = object_record({"kwargs": {"collection_name": "fixture", "limit": 5, "using": "sparse"}})
        wire = object_record({"limit": 5, "using": "sparse"})
        start = dict(collection="fixture", mode="sparse", k=5)
        failed_scope = start | {"baseline_search_id": "first", "qdrant_query_id": "failed"}
        valid_scope = start | {"baseline_search_id": "second", "qdrant_query_id": "valid"}
        failed = dict(query_id="failed", scope=failed_scope, exception="ResponseHandlingException",
                      point_count=0, points=empty, request=request)
        valid = dict(query_id="valid", scope=valid_scope, exception=None, point_count=0, points=empty, request=request)
        first_http = dict(method="POST", path="/collections/fixture/points/query", scope=failed_scope,
                          http_status=None, exception="ResponseHandlingException", request=wire, response=None)
        final_http = first_http | dict(scope=valid_scope, http_status=200, exception=None,
                                      response=object_record({"status": "ok", "result": {"points": []}}))
        precomputed = dict(qdrant_query=[failed, valid], qdrant_http=[first_http, final_http],
                           baseline_final_documents=[dict(scope=start | {"baseline_search_id": "second"},
                                                          documents=empty)])
        lineage = dict(baseline_candidate_conversion=[dict(input_is_precomputed=True, candidates=empty)])
        if change == "two_successes":
            failed["exception"] = None
        elif change == "missing_http":
            precomputed["qdrant_http"].pop(0)
        elif change == "different_wire":
            first_http["request"] = object_record({"limit": 10, "using": "sparse"})
        elif change == "other_k":
            failed_scope["k"] = 10

        def verify():
            return baseline_retrieval(tmp_path, lineage, precomputed, [], {"k": 5, "method": "sparse"},
                                      requires_http=True)

        if change is None:
            verify()
        else:
            with pytest.raises(ValueError, match="Qdrant"):
                verify()


def test_freeze_accepts_definitive_artifacts_only_and_isolates_identity(tmp_path):
    graph = dict(kg_snapshot_sha256="graph", kg_snapshot_statements=10, kg_snapshot_digest_method="canonical")
    index = dict(embedding_digest="encoder")
    manifest = dict(graph=graph, index=index, collection="definitive", inputs={"gold": "pinned"})
    a, b = (tmp_path / n for n in ("a", "b"))
    a.mkdir()
    b.mkdir()
    one = freeze_execution(a, manifest, graph, index, "definitive")
    assert freeze_execution(a, manifest, graph, index, "definitive") == one
    assert freeze_execution(b, manifest, graph, index, "definitive")["campaign_id"] != one["campaign_id"]
    with pytest.raises(ValueError, match="difere|diverge"):
        freeze_execution(a, manifest, graph | {"kg_snapshot_sha256": "changed"}, index, "definitive")
    with pytest.raises(ValueError, match="outra configuração"):
        freeze_execution(a, manifest | {"inputs": {"gold": "changed"}}, graph, index, "definitive")
    with pytest.raises(ValueError, match="vazio"):
        c = tmp_path / "c"
        c.mkdir()
        (c / "resultado-anterior").touch()
        freeze_execution(c, manifest, graph, index, "definitive")


@pytest.mark.parametrize("mode,kind", [("hybrid", "correct"), ("sparse", "incorrect"),
                                      ("dense", "abstention"), ("dense", "no_candidates")])
def test_native_result_http_journals_resume_portability_and_gold_isolation(tmp_path, monkeypatch, mode, kind):
    executor = load_executor()
    root = tmp_path / "new"
    model_dir = root / "qwen"
    receipts = model_dir / "http" / "baseline-case"
    audit_dir = root / "retrieval-audit"
    monkeypatch.setattr(executor, "NEW_CAMPAIGN", True)
    monkeypatch.setattr(executor, "CAMPAIGN_ID", "fixture-new-campaign")
    monkeypatch.setattr(executor, "WORK", root)
    monkeypatch.setattr(executor.reference, "STOP", Event())
    monkeypatch.setattr(runner, "RESULTS_DIR", model_dir / "baseline" / "results")
    monkeypatch.setattr(runner, "TRACES_DIR", model_dir / "baseline" / "traces")
    monkeypatch.setattr(runner, "RETRIEVAL_AUDIT_DIR", audit_dir)
    settings = json.loads(executor.REGISTER.read_text())["configuracao"]["modelos"]["qwen"]
    budget = SimpleNamespace(reserve=lambda _: True, settle=lambda *args: None)
    calls = []
    other = {"code": "456", "description": "Tubo alternativo", "justification": "Escolha simulada."}
    answer = [] if kind in {"abstention", "no_candidates"} else [other if kind == "incorrect" else CHOICE]

    def wire(_transport, request):
        calls.append(request.content)
        return httpx.Response(200, request=request, json={
            "id": "gen-fixture", "object": "chat.completion", "created": 1, "model": settings["model"],
            "provider": "fixture", "choices": [{"index": 0, "finish_reason": "stop", "message": {
                "role": "assistant", "content": json.dumps({"candidates": answer, "diagnostico": DIAGNOSTIC}),
            }}], "usage": {"prompt_tokens": 23, "completion_tokens": 12, "total_tokens": 35, "cost": 0},
        })

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", wire)
    transport = type("FixtureTransport", (executor.Transport,), {"model": settings})
    chunk = {"chunk_id": "case", "text": "Serviço-alvo: tubo de PVC", "input_origin": "memorial"}
    gold = {"chunk_id": "case", "gold_items": [{"gold_disambiguation": [{"code": "123"}]}]}
    plan = plan_inputs([chunk], {"case": gold}, {
        "campaign_id": executor.CAMPAIGN_ID, "model_slug": "qwen", "modelo": settings,
        "arm": mode, "candidate_k": 15,
    })["case"]
    client = QdrantClient(":memory:")
    monkeypatch.setattr(qdrant_simple, "QdrantClient", lambda **kwargs: client)
    monkeypatch.setattr(qdrant_simple, "FastEmbedSparse", lambda **kwargs: Lexical())
    index = qdrant_simple.QdrantSinapi(
        collection_name="fixture", dense_provider="fixture", dense_model="fixture", dense_size=2,
        dense_embeddings=Dense(),
    )
    index.create_collection()
    if kind != "no_candidates":
        client.upsert("fixture", [
            models.PointStruct(id=position, vector={"dense": [1., 0.],
                               "sparse": models.SparseVector(indices=[7], values=[1.])},
                               payload={"page_content": label, "metadata": {"codigo_sinapi": code, "classe_sinapi": "INHI"}})
            for position, (code, label) in enumerate([("123", "Tubo"), ("456", "Tubo alternativo")], 1)
        ])

    def execute(reference):
        with audit_run(audit_dir, method=mode, model=settings["model_key"], service_id="case", limits=[15]) as audit:
            documents = index.similarity_search(chunk["text"], k=15, mode=mode, deduplicate=True)
            chosen = [baseline._candidate_from_document(doc, rank=i) for i, doc in enumerate(documents, 1)]
        with httpx.Client(transport=transport(receipts, budget), trust_env=False) as client:
            llm = ChatOpenAI(model=settings["model"], api_key="fixture", temperature=0, http_client=client,
                             max_retries=0, base_url="https://fixture.invalid/api/v1",
                             extra_body={"provider": {"require_parameters": True}, "reasoning": settings["reasoning"],
                                         "max_tokens": settings["max_tokens"]})
            monkeypatch.setattr(baseline, "get_llm", lambda *a, **kw: llm)
            return runner.run_benchmark_chunk_item(chunk, reference, model_key=settings["model_key"],
                experiment_id=f"independente-{mode}-k15", project_name="fixture", retrieval_mode=mode, top_k=15,
                collection_name="fixture", qdrant_url="http://fixture.invalid",
                dense_provider="ollama", dense_model="fixture", dense_vector_size=2,
                dense_base_url=None, dense_api_key=None, sinapi_classes=["INHI"], disambiguation_mode="llm",
                disambiguation_top_k=1, temperature=0, reasoning_effort=None, langfuse_enabled=False,
                local_trace_enabled=True, precomputed_candidates=chosen,
                precomputed_retrieval=audit.reference | {"duration_seconds": 0.1})

    first = execute(gold)
    assert first["status"] == "success", first["error"]
    # Simulate power loss before result persistence, then resume from the already archived physical response.
    alternative_gold = {"chunk_id": "case", "gold_items": [{"gold_disambiguation": [{"code": "gold-only-999"}]}]}
    later = execute(alternative_gold)
    assert later["status"] == "success", later["error"]
    assert first["pipeline_result"][0]["disambiguation"] == later["pipeline_result"][0]["disambiguation"]
    assert len(calls) == (0 if kind == "no_candidates" else 1)
    assert all(b"gold-only-999" not in body for body in calls)
    assert bool(list(receipts.glob("reuses.jsonl"))) == bool(calls)
    result_path = runner.get_result_path(settings["model_key"], "case", f"independente-{mode}-k15", "fixture")
    later.update(condition=plan["condition"], experiment_fingerprint=plan["fingerprint"], gold_items=gold["gold_items"])
    later["trace"]["campaign_relative_path"] = Path(later["trace"]["path"]).relative_to(root).as_posix()
    atomic_json(result_path, later)
    assert current_result(result_path, "case", plan)
    projection = individual(later, plan["condition"], later["pipeline_result"][0], {"123"})
    assert projection["outcome"] == ("empty" if kind in {"abstention", "no_candidates"} else kind)
    pointers = validate_evidence(later, result_path, plan["condition"])
    exported = tmp_path / "subset"
    export_case(root, exported, {"result_path": result_path.relative_to(root).as_posix()}, pointers)
    copied = tmp_path / "transferred"
    copytree(root, copied)
    relocated = copied / result_path.relative_to(root)
    assert current_result(relocated, "case", plan)
    if calls:
        response = next(copied.glob("**/*-response.json"))
        response.write_bytes(b"damaged")
        assert current_result(relocated, "case", plan) is None
        # A missing receipt preserves uncertainty and blocks another physical send.
        next(receipts.glob("*-receipt.json")).unlink()
        with pytest.raises(executor.UnsafeResume, match="desfecho incerto"):
            execute(gold)
        assert executor.reference.STOP.is_set()
        assert len(calls) == 1
    else:
        next(copied.glob("**/objects/*/*.gz")).unlink()
        assert current_result(relocated, "case", plan) is None


def test_full_matrix_aggregation_from_observed_synthetic_records(tmp_path):
    refs = {"a": {"project": "o1", "origin": "memorial", "sinapi_class": "INHI", "codes": ["1"]},
            "b": {"project": "o2", "origin": "quantitativos", "sinapi_class": "INEL", "codes": ["2"]}}
    entries = {"a": {"text": "Tubo"}, "b": {"text": "Disjuntor"}}
    matrix = {}
    for model, k, arm in product(("gemini", "inkling", "qwen", "nano"), LIMITS, METHODS):
        rows = {}
        for i, service in refs.items():
            code, = service["codes"]
            ok = i == "a" or (arm == "hybrid" and k >= 15)
            rows[i] = dict(id=i, candidates=[code], first_acceptable_rank=1, selected=[code] if ok else [],
                           outcome="correct" if ok else "empty", calls=1, calls_with_usage=1,
                           calls_by_step=[("llm_rerank", 2)],
                           token_fields={**dict.fromkeys(("input_tokens", "output_tokens", "reasoning_tokens"), 1),
                                         "total_tokens": 2},
                           reason_empty=None if ok else "selecao_vazia", trace_path=f"{i}.json")
            rows[i].update(usage_detail([("llm_rerank", rows[i]["token_fields"])]))
            if arm == "chain-kg":
                rows[i].update(
                    loss="acerto" if ok else "decisão final", classes=["INHI"], groups=["G"], books=["B"],
                    branch_count=1, route_sizes=[1]*5, exposure=[], empty_gold_attributes=True,
                    intermediate={f"{field}_hit": {"hits": 1} for field in ("sinapi_class","functional_group","caderno","component")},
                    attributes={"fp": 1}, attributes_top1={"evaluated": False}, gold_attribute_coverage="explicit_empty",
                )
        matrix[model, k, arm] = rows
    summary = aggregate(matrix, refs, entries, tmp_path)
    assert summary == {"records": 160, "conditions": 80, "correct": 92}
    assert len((tmp_path / "contrastes-disponibilidade-e-consumo.csv").read_text().splitlines()) == 61
    assert len((tmp_path / "transicoes.csv").read_text().splitlines()) == 65
