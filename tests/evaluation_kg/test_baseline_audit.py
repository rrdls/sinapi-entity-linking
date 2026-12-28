import gzip
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from qdrant_client import QdrantClient, models

from sinapi import qdrant_simple
from src.baseline_audit import qdrant_wire
from src.evaluation_kg.index_archive import archive_collection
from src.retrieval_audit import audit_run
from test_decision_audit import CHOICE, DIAGNOSTIC, load_executor
from test_qdrant_retrieval_modes import Dense, Lexical
from test_retrieval_audit import journal, content


@pytest.mark.parametrize("mode", ["dense", "sparse", "hybrid"])
def test_raw_points_scores_and_cache_preservation(tmp_path, monkeypatch, mode):
    client = QdrantClient(":memory:")
    dense, lexical = Dense(), Lexical()
    monkeypatch.setattr(qdrant_simple, "QdrantClient", lambda **kw:client)
    monkeypatch.setattr(qdrant_simple, "FastEmbedSparse", lambda **kw:lexical)
    index = qdrant_simple.QdrantSinapi(
        dense_provider="fixture", dense_model="fixture", dense_size=2, dense_embeddings=dense,
    )
    index.create_collection()
    index.instrument_embeddings(cache_size=4)
    client.upsert("sinapi", [
        models.PointStruct(id=i, vector={"dense":[1.,0.], "sparse":models.SparseVector(indices=[7],values=[1.])},
                           payload={"page_content":f"composição {i}","metadata":{"codigo_sinapi":code,"classe_sinapi":"INHI"}})
        for i,code in [(1,"5"),(2,"5"),(3,"6"),(4,"7")]
    ])
    expected = index.similarity_search("tubulação", k=4, mode=mode)
    with audit_run(tmp_path, service_id="sample", method=mode, limits=[4]) as audit:
        first = index.similarity_search("tubulação", k=4, mode=mode)
        other = index.similarity_search("SIFÃO", k=4, mode=mode)
        equal = index.similarity_search("SIFÃO", k=4, mode=mode)
    assert first == expected and other == equal
    events = journal(audit)
    searches = [e for e in events if e["type"]=="qdrant_query"]
    assert len(searches)==3
    for search in searches:
        params = json.loads(content(audit,search["request"]))["kwargs"]
        points = json.loads(content(audit,search["points"]))
        assert len(points)==4
        assert all("score" in row["point"] for row in points)
        assert "score" not in first[0].metadata
        if mode=="hybrid":
            assert params["query"]=={"fusion":"rrf"}
            assert [x["limit"] for x in params["prefetch"]]==[8,8]
            assert params["limit"]==16
            assert search["hybrid_prefetch_ranks"]=="not_returned"
        else:
            assert params["using"]==mode
    logical = [event for event in events if event["type"]=="embedding_logical"]
    assert any(e["cache_hit"] and e["origin"] for e in logical)
    assert any(e["text"]=="SIFAO" for e in logical)
    dedup = [e for e in events if e["type"]=="baseline_deduplication"]
    assert any(item["status"]=="duplicate_code" for e in dedup for item in e["operations"])
    if mode != "hybrid":
        assert any(len({row["point"]["score"] for row in json.loads(content(audit, search["points"]))}) == 1
                   for search in searches)
    else:
        assert len([e for e in events if e["type"] == "hybrid_program_order"]) == 3


def test_wire_boundary_keeps_raw_body_without_headers_and_preserves_failure(tmp_path):
    request = httpx.Request("POST","https://fixture.invalid/collections/c/points/query?timeout=5",
                            json={"limit":5},headers={"Authorization":"fixture-secret"})
    raw = b'{"result":{"points":[]},"time":0.25}'
    def send(req):
        return httpx.Response(200,content=raw,request=req)
    with audit_run(tmp_path,stage="test") as audit:
        assert qdrant_wire(request,send).content==raw
        with pytest.raises(httpx.ReadTimeout):
            qdrant_wire(request, lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("offline")))
    events = [e for e in journal(audit) if e["type"]=="qdrant_http"]
    assert content(audit,events[0]["request"])==request.content
    assert content(audit,events[0]["response"])==raw
    assert events[1]["exception"]=="ReadTimeout"
    assert "fixture-secret" not in json.dumps(events)


def test_sparql_external_cache_preserves_physical_origin_across_runs(tmp_path, monkeypatch):
    executor = load_executor()
    reference = executor.reference
    reference.cached_select.cache_clear()
    endpoint = "http://fixture.invalid/repositories/samples"
    store = reference.GraphDBKGStore(endpoint)
    observed = []
    def original(store, query):
        from src.retrieval_audit import ACTIVE
        audit = ACTIVE.get()
        audit.queries.append(audit.emit("sparql_query", sparql=query))
        observed.append(query)
        return [{"code":{"value":"5","type":"literal"}}]
    monkeypatch.setattr(reference,"select",original)
    try:
        with audit_run(tmp_path, service_id="one") as before:
            first = reference.guarded_select(store,"SELECT * WHERE {}")
        with audit_run(tmp_path, service_id="two") as after:
            second = reference.guarded_select(store,"SELECT * WHERE {}")
    finally:
        reference.cached_select.cache_clear()
    assert first == second and len(observed)==1
    issued,= [e for e in journal(before) if e["type"]=="sparql_query"]
    reused,= [e for e in journal(after) if e["type"]=="sparql_logical"]
    assert reused["origin"]=={"run_id":before.run_id,"query_id":issued["id"]}
    assert reused["cache_hit"] and not reused["physical_attempts"]


def test_index_archive_uses_snapshot_and_full_vectors_without_search(tmp_path):
    class Response:
        def __enter__(self): return self
        def __exit__(self,*_): pass
        def raise_for_status(self): pass
        def iter_bytes(self): return iter([b"synthetic native snapshot"])
    class Http:
        def stream(self,verb,url,timeout):
            assert verb=="GET" and url.endswith("/snapshots/fixture.snapshot")
            return Response()
    class Client:
        def get_collection(self,collection):
            return SimpleNamespace(model_dump=lambda **kw:{"points_count":1,"config":{"params":{"hnsw":"fixture"}}})
        def create_snapshot(self,**kw):
            return SimpleNamespace(name="fixture.snapshot")
        def scroll(self,**kw):
            assert kw["with_vectors"] and kw["with_payload"]
            return [models.Record(id=1,vector={"dense":[1.,0.],"sparse":models.SparseVector(indices=[7],values=[1.])},
                                  payload={"metadata":{"codigo_sinapi":"5","classe_sinapi":["INHI"]}})],None
        def info(self):
            return SimpleNamespace(version="fixture")
    graph = tmp_path/"g.nq.gz"
    graph.write_bytes(gzip.compress(
        b'<urn:5> a <https://example.org/sinapi-kg/ontology/ServicoSinapi> .\n'
        .replace(b' a ',b' <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> ') +
        b'<urn:5> <https://example.org/sinapi-kg/ontology/codigoSinapi> "5" .\n'
        b'<urn:5> <https://example.org/sinapi-kg/ontology/classeSinapiCodigo> "INHI" .\n'
    ))
    report = archive_collection("http://fixture.invalid","c",tmp_path/"index",client=Client(),http=Http(),
                                classes=["INHI"],graph_snapshot=graph)
    assert report["eligible_codes_match"]
    assert (tmp_path/"index"/report["archive"]["path"]).read_bytes()==b"synthetic native snapshot"
    data = json.loads(gzip.decompress((tmp_path/"index"/report["points"]["path"]).read_bytes()))
    assert data["vector"]["sparse"]["indices"]==[7]


def test_physical_accounting_keeps_zero_missing_and_shared_apart(tmp_path):
    from scripts.apurar_consumo_fisico import measure
    lane = tmp_path/"nano/http/chain-kg-example"
    lane.mkdir(parents=True)
    (lane/"0001-receipt.json").write_text(json.dumps({
        "attempt_id":"same-call-1","http":200,"finish":["stop"],"reported_cost_usd":0,
        "usage":{"prompt_tokens":15,"prompt_tokens_details":{"cached_tokens":0}},
    }))
    (lane/"0002-receipt.json").write_text(json.dumps({
        "attempt_id":"same-call-2","original_http":200,"http":422,"failure":"generation_limit",
        "finish":["length"],"reservation_usd":0.02,"reported_cost_usd":None,
    }))
    (lane/"0003-reservation.json").write_text("{}")
    (lane/"reuses.jsonl").write_text('{"response":"0001-response.json"}\n')
    report=measure(tmp_path)
    assert report["counts"]["physical_attempts"]==2
    assert report["counts"]["regular"]==report["counts"]["failed_or_unfinished"]==1
    assert report["counts"]["reported_cost_usd_informed"]==report["counts"]["cached_tokens_informed"]==1
    assert report["reported_sums"]["reported_cost_usd"]==report["reported_sums"]["cached_tokens"]==0
    assert report["counts"]["logical_reuses"]==report["counts"]["pending_reservations"]==1
