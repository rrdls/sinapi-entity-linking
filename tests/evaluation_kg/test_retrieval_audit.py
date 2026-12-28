import gzip
import json
from pathlib import Path

import pytest
import requests

from chain_kg import graphdb_store
from chain_kg import pipeline as kg
from chain_kg.kg_store import ServiceCandidate
from src.retrieval_audit import audit_run


def binding(value, kind="literal", **metadata):
    return {"type": kind, "value": str(value), **metadata}


def composition(code, suffix, component, diameter, score):
    return {
        "service": binding(f"urn:composition:{suffix}", "uri"), "code": binding(code),
        "desc": binding('PEÇA NOMINAL DN 50 MM (1 1/2")' if suffix == "a" else "PEÇA"),
        "componentLabel": binding(component), "functionalGroupId": binding("G1"),
        "attrPred": binding(graphdb_store.KG_NS + "DIAMETRO", "uri"),
        "value": binding(f"urn:label:{diameter}", "uri"),
        "valueLabel": binding(diameter, **{"xml:lang": "pt"}), "score": binding(score),
    }


def response(rows, status=200):
    item = requests.Response()
    item.status_code = status
    item.url = "http://graph.fixture/repositories/case"
    item._content = json.dumps({"head": {"vars": sorted({key for row in rows for key in row})},
                                "results": {"bindings": rows}}, ensure_ascii=False).encode()
    item.headers["Content-Type"] = "application/sparql-results+json"
    return item


def journal(audit):
    return [json.loads(line) for line in gzip.open(audit.root / audit.reference["events"], "rt", encoding="utf-8")]


def content(audit, reference):
    return gzip.decompress((audit.root / reference["path"]).read_bytes())


def test_query_body_exact_empty_failure_and_distinct_ids_for_equal_results(tmp_path, monkeypatch):
    requests_seen = []
    observed = [response([]), response([]), response([], 503), requests.Timeout("private URL")]
    def post(_, endpoint, *, data, **kwargs):
        requests_seen.append((endpoint,data,kwargs))
        next_item = observed.pop(0)
        if isinstance(next_item, Exception):
            raise next_item
        return next_item
    monkeypatch.setattr(requests.Session, "post", post)
    store = graphdb_store.GraphDBKGStore("http://graph.fixture/repositories/case?token=private")
    original = "\n SELECT ?s WHERE { ?s ?p ?o . }\n"
    with audit_run(tmp_path, service_id="fixture", model="mock") as audit:
        with store.capture_sparql_queries() as old_capture:
            assert store._select(original) == []
            assert store._select(original) == []
            with pytest.raises(requests.HTTPError):
                store._select(original)
            with pytest.raises(requests.Timeout):
                store._select(original)
    events = [e for e in journal(audit) if e["type"] == "sparql_query"]
    assert len(requests_seen) == len(events) == len(old_capture) == 4
    assert len({e["id"] for e in events}) == 4
    assert [e["status"] for e in events] == ["empty","empty","failed","failed"]
    assert [e["error_type"] for e in events] == [None,None,"HTTPError","Timeout"]
    assert [e["row_count"] for e in events] == [0,0,None,None]
    assert events[0]["response"] == events[1]["response"]
    assert events[2]["http_status"] == 503 and events[3]["response"] is None
    assert all(e["sparql"] == original for e in events)
    assert "token=private" not in json.dumps(events)


def test_cut_before_limit_keep_rdf_bindings_order_duplicates_and_materialized_lists(tmp_path, monkeypatch):
    bindings = [
        composition("2", "b", "A", "40 MM", 0), composition("1", "a", "A", "35 MM", 0),
        composition("1", "a", "A", "50 MM", 0), composition("1", "a", "A", "50 MM", 0),
    ]
    seen = []
    def post(_, endpoint, *, data, **kwargs):
        seen.append(data["query"])
        return response(bindings)
    monkeypatch.setattr(requests.Session, "post", post)
    store = graphdb_store.GraphDBKGStore()
    arguments = dict(caderno="BOOK", componente="A", attributes={}, limit=1)
    expected = store.search_services(**arguments)
    with audit_run(tmp_path, service_id="fixture", limits=[1]) as audit:
        result = store.search_services(**arguments)
    assert result == expected and len(result) == 1
    assert seen[0] == seen[1] and "LIMIT" not in seen[1]
    assert result[0].attributes == {"DIAMETRO": "50 MM"}
    observed = journal(audit)
    query, = [e for e in observed if e["type"] == "sparql_query"]
    search, = [e for e in observed if e["type"] == "candidate_search"]
    assert json.loads(content(audit, query["response"]))["results"]["bindings"] == bindings
    assert query["row_count"] == 4 and query["scope"]["parameters"]["python_limit"] == 1
    assert search["query_id"] == query["id"] and search["server_limit"] is None
    assert search["before_limit"] == list(reversed(search["occurrence_order"]))
    assert search["retained"] == [search["before_limit"][0]]
    assert search["discarded"] == [search["before_limit"][1]]
    assert json.loads(content(audit, search["materialized"]))[1]["attribute_evidence"] == {
        "DIAMETRO": ["35 MM", "50 MM"],
    }


def test_branch_paths_correction_duplicates_and_consolidation_no_interference(tmp_path, monkeypatch):
    seen = []
    def post(_, endpoint, *, data, **kwargs):
        query = data["query"]
        seen.append(query)
        if "SELECT DISTINCT ?componentLabel" in query:
            labels = ["A"] if 'UCASE("NORMAL")' in query else []
            return response([{"componentLabel": binding(label)} for label in labels])
        original = "A" if 'UCASE("A")' in query else "FALLBACK"
        if original == "A":
            return response([composition("1","a","A","50 MM",2),
                             composition("4","wrong","A","75 MM",0)])
        return response([composition("1","b","FALLBACK","40 MM",2),
                         composition("2","c","FALLBACK","40 MM",2)])
    monkeypatch.setattr(requests.Session, "post", post)
    store = graphdb_store.GraphDBKGStore()
    inputs = [
        {"component_item": kg.ClassComponentResolutionCandidate(caderno="BOOK", componente=name,
                                                                grupo_funcional_id="G1"),
         "attributes": {"DIAMETRO": "40 MM"},
         "retrieval_identity": {"branch_id": f"branch-{name}", "classes": ["INHI"]},
         "attribute_audit": {"call_id": f"call-{name}"}}
        for name in ("NORMAL","FALLBACK")
    ]
    target = 'Peça nominal de 1 1/2"'
    params = dict(kg_store=store, retrieval_inputs=inputs, limit_candidates=1,
                  product_text=f"Serviço-alvo: {target}\nContexto documental:\n{target}")
    expected = kg._retrieve_class_component_branches(**params)
    previous_queries = seen.copy()
    seen.clear()
    with audit_run(tmp_path, service_id="fixture", model="mock", limits=[1]) as audit:
        actual = kg._retrieve_class_component_branches(**params)
    assert actual == expected and previous_queries == seen
    assert [x.codigo_sinapi for x in actual[1]] == ["1"]
    events = journal(audit)
    queries = {e["id"]:e for e in events if e["type"] == "sparql_query"}
    expansions = [e for e in events if e["type"] == "component_expansion"]
    assert expansions[1]["graph_labels"] == [] and expansions[1]["fallback"] == "normalized_label"
    assert queries[expansions[1]["query_id"]]["status"] == "empty"
    branches = [e for e in events if e["type"] == "branch_retrieval"]
    corrected, other = branches
    assert corrected["branch_id"] == "branch-NORMAL" and corrected["attribute_call_id"] == "call-NORMAL"
    assert corrected["requested_after"] == {"DIAMETRO": "50 MM"}
    assert corrected["used_search_pass"] == "corrected" and other["used_search_pass"] == "initial"
    assert ' "40 MM")' in queries[corrected["initial_queries"][0]]["sparql"]
    assert ' "50 MM")' in queries[corrected["corrected_queries"][0]]["sparql"]
    assert set(corrected["initial_occurrences"]).isdisjoint(corrected["used_occurrences"])
    rule, = [e for e in events if e["type"] == "diameter_inference" and e["result"] == "50 MM"]
    assert rule["evidence"][0]["occurrence"] in corrected["initial_occurrences"]
    cuts = [e for e in events if e["type"] == "candidate_cut"]
    assert cuts[0]["attribute_checks"][1]["conflicts"]["DIAMETRO"]["candidate"] == "75 MM"
    assert len(cuts[1]["discarded_by_limit"]) == 1
    assert cuts[2]["deduplication"][0]["reason"] == "first_at_equal_score"
    assert len(cuts[2]["retained"]) == 1 and len(cuts[2]["metadata_branch_by_code"]) == 1


def test_filter_records_missing_optional_values_operators_and_special_cable_rule():
    candidate = ServiceCandidate("1","CABO DE COBRE 10 MM²","BOOK","CABO",
                                 attributes={"SECAO":"SEÇÃO ≤ 16 MM²","ALTURA":"≤ 20","COR":"AZUL"},
                                 matched_attributes={"COR":"VERMELHO"})
    checks = []
    attrs = {"SECAO":"10 MM²","ALTURA":"≥ 20","COR":"VERMELHO","DIAMETRO":"20 MM","OUTRO":"n/a"}
    assert kg._candidate_attribute_conflicts(candidate, attrs, checks) == kg._candidate_attribute_conflicts(candidate, attrs) == {}
    assert [entry["rule"] for entry in checks] == [
        "catalogue_cable_nominal_section", "scalar_normalized_slug_and_operator_overlap",
        "matched_rdf_label_normalized_slug_and_operator_overlap", "unknown_scalar_no_exclusion",
        "ignored_placeholder",
    ]


def test_existing_snapshot_is_archived_as_queryable_graph_with_same_digest(tmp_path, monkeypatch):
    from hashlib import sha256
    from rdflib import Dataset, URIRef
    store = graphdb_store.GraphDBKGStore()
    graph_rows = [b"<urn:s> <urn:p> <urn:o> <urn:g> .", b'<urn:s> <urn:q> "b" .']
    class Export:
        headers = {"Content-Type": "application/n-quads"}
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def raise_for_status(self): pass
        def iter_lines(self): return iter(graph_rows)
    calls = []
    def get(*args, **kwargs):
        calls.append((args,kwargs))
        return Export()
    monkeypatch.setattr(store, "list_sinapi_classes", lambda: {"INHI":"Instalações"})
    monkeypatch.setattr(graphdb_store.requests, "get", get)
    with audit_run(tmp_path, stage="preflight") as audit:
        version = store.snapshot_provenance()
    assert len(calls) == 1
    event, = [item for item in journal(audit) if item["type"] == "graph_snapshot"]
    data = content(audit, event["snapshot"])
    assert sha256(data).hexdigest() == event["snapshot"]["sha256"] == version["kg_snapshot_sha256"]
    graph = Dataset(default_union=True).parse(data=data, format="nquads")
    assert (URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o")) in graph
