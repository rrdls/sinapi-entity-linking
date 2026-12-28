"""One deterministic differential probe. Run separately with each revision on PYTHONPATH."""

from contextlib import ExitStack
from functools import lru_cache
import json
from pathlib import Path
import sys
from unittest.mock import patch

from langchain_core.embeddings import Embeddings
from langchain_qdrant import SparseEmbeddings, SparseVector
from qdrant_client import QdrantClient, models
import requests

from chain_kg import pipeline as kg
from chain_kg.benchmark_runner import run_benchmark_chunk_item_variants
from chain_kg.graphdb_store import KG_NS
from semantic_baseline import pipeline as baseline
from semantic_baseline.benchmark_runner import run_benchmark_chunk_item
from sinapi import qdrant_simple


class Dense(Embeddings):
    def embed_documents(self, texts):
        return [[1., 0.] for _ in texts]

    def embed_query(self, text):
        return [1., 0.]


class Sparse(SparseEmbeddings):
    def embed_documents(self, texts):
        return [SparseVector(indices=[7], values=[1.]) for _ in texts]

    def embed_query(self, text):
        return SparseVector(indices=[7], values=[1.])


choices = [{"code": "123", "description": "Peça", "justification": "Fixture"}]
options = [
    dict(classe="INHI", grupo_funcional_id="G1", grupo_funcional_label="Água", caderno="B1", componente=part)
    for part in ("NORMAL", "FALLBACK")
]
answers = {
    "SinapiClassClassificationResult": {"classes": [{"codigo": "INHI", "trecho": "peça"}]},
    "FunctionalGroupClassificationResult": {"groups": [{"classe": "INHI", "grupo_funcional_id": "G1",
                                                          "trecho": "peça"}]},
    "CadernoClassificationResult": {"items": [{"caderno": "B1", "classe": "INHI", "grupo_funcional_id": "G1",
                                               "trecho": "peça"}]},
    "ClassComponentResolutionResult": {"component_candidates": [{"caderno": "B1", "grupo_funcional_id": "G1",
                                                                "componente": part} for part in ("NORMAL", "FALLBACK")]},
    "AttributeResolutionResult": {"attributes": [{"name": "DIAMETRO", "value": "40 MM"}]},
    "DisambiguationResultTop1": {"candidates": choices},
    "BaselineRerankResultTop1": {"candidates": choices},
}


def binding(value, kind="literal"):
    return {"type": kind, "value": str(value)}


def composition(code, component, diameter, score):
    return {
        "service": binding(f"urn:fixture:{code}-{component}", "uri"), "code": binding(code),
        "desc": binding('PEÇA NOMINAL DN 50 MM (1 1/2")'), "componentLabel": binding(component),
        "functionalGroupId": binding("G1"), "attrPred": binding(KG_NS + "DIAMETRO", "uri"),
        "value": binding(f"urn:valor:{diameter}", "uri"), "valueLabel": binding(diameter), "score": binding(score),
    }


def action(output):
    calls, queries = [], []
    qdrant = QdrantClient(":memory:")
    sparse = Sparse()

    class Scripted:
        def with_structured_output(self, schema, *, include_raw=False):
            self.schema, self.raw = schema, include_raw
            return self

        def invoke(self, prompt, config=None):
            calls.append((self.schema.__name__, prompt))
            data = answers[self.schema.__name__]
            parsed = self.schema.model_validate(data)
            if self.raw:
                return {"raw": {"content": json.dumps(data)}, "parsed": parsed, "parsing_error": None}
            return parsed

    def sparql(_session, endpoint, *, data, **kwargs):
        query = data["query"]
        queries.append(query)
        if "SELECT DISTINCT ?componentLabel" in query:
            rows = [{"componentLabel": binding("A")}] if 'UCASE("NORMAL")' in query else []
        elif 'UCASE("A")' in query:
            rows = [composition("123", "A", "50 MM", 2), composition("999", "A", "75 MM", 0)]
        else:
            rows = [composition("123", "FALLBACK", "40 MM", 2), composition("124", "FALLBACK", "40 MM", 2)]
        result = requests.Response()
        result.status_code = 200
        result.url = endpoint
        result._content = json.dumps({"results": {"bindings": rows}}).encode()
        return result

    target = {'chunk_id': "sintetico", "text": 'Serviço-alvo: peça nominal de 1 1/2"\nContexto documental:\nFornecimento de peça nominal de 1 1/2" conforme o detalhe.'}
    with ExitStack() as stack:
        stack.enter_context(patch.object(kg, "get_llm", lambda *a, **kw: Scripted()))
        stack.enter_context(patch.object(baseline, "get_llm", lambda *a, **kw: Scripted()))
        stack.enter_context(patch.object(kg, "_functional_groups_for_classes", lambda *a: options))
        stack.enter_context(patch.object(kg, "_caderno_entries_for_functional_groups", lambda *a: options))
        stack.enter_context(patch.object(kg, "_component_entries_for_functional_groups", lambda *a: options))
        stack.enter_context(patch.object(kg, "_format_caderno_entries_with_scopes", lambda *a: "B1 | INHI | G1"))
        stack.enter_context(patch.object(kg, "_build_attribute_resolution_example", lambda **kw: "Exemplo sintético."))
        stack.enter_context(patch.object(kg.GraphDBKGStore, "list_sinapi_classes", lambda *a: {"INHI": "Hidráulica"}))
        stack.enter_context(patch.object(kg.GraphDBKGStore, "require_sinapi_classes", lambda *a: {"INHI": "Hidráulica"}))
        stack.enter_context(patch.object(kg.GraphDBKGStore, "get_component_attribute_combinations",
                                         lambda *a, **kw: [{"DIAMETRO": "40 MM"}, {"DIAMETRO": "50 MM"}]))
        stack.enter_context(patch.object(requests.Session, "post", sparql))
        stack.enter_context(patch.object(qdrant_simple, "QdrantClient", lambda **kw: qdrant))
        stack.enter_context(patch.object(qdrant_simple, "FastEmbedSparse", lambda **kw: sparse))
        index = qdrant_simple.QdrantSinapi(dense_provider="fixture", dense_model="fixture", dense_size=2,
                                          dense_embeddings=Dense())
        index.create_collection()
        if hasattr(index, "instrument_embeddings"):
            index.instrument_embeddings(cache_size=4)
        else:
            for embedding in (index.dense_embeddings, index.sparse_embeddings):
                object.__setattr__(embedding, "embed_query", lru_cache(maxsize=4)(embedding.embed_query))
        qdrant.upsert("sinapi", [
            models.PointStruct(id=i, vector={"dense": [1., 0.], "sparse": models.SparseVector(indices=[7], values=[1.])},
                               payload={"page_content": f"Peça {code}",
                                        "metadata": {"codigo_sinapi": code, "classe_sinapi": "INHI"}})
            for i, code in ((1, "123"), (2, "123"), (3, "124"))
        ])

        def project(item):
            return {
                "accepted": [item.get(key) for key in (
                    "sinapi_classification", "functional_group_classification",
                    "caderno_classification",
                )],
                "components": (item.get("component_resolution") or {}).get("selected"),
                "candidates": item["candidates"],
                "decision": item["disambiguation"],
                "branches": [{key: value for key, value in branch.items() if key != "attribute_audit"}
                             for branch in item["component_branches"]]
                if "baseline" not in item else None,
            }

        def strip_instrumentation(value):
            if isinstance(value, list):
                return [strip_instrumentation(x) for x in value]
            if isinstance(value, dict):
                return {key: strip_instrumentation(field) for key, field in value.items()
                        if key not in {"diagnostico", "decision_audit", "attribute_audit"}}
            return value

        def run_with_gold(code):
            calls.clear()
            queries.clear()
            gold = {"chunk_id": "sintetico", "gold_items": [{"gold_disambiguation": [{"code": code}]}]}
            kg_rows = run_benchmark_chunk_item_variants(
                target, gold, model_key="gemini-3.1-flash-lite", project_name=None, temperature=0,
                reasoning_effort=None, disambiguation_mode="llm", disambiguation_top_k=1, langfuse_enabled=False,
                local_trace_enabled=False, experiment_ids_by_limit={1: "diff1", 3: "diff3"},
                graphdb_endpoint="http://fixture.invalid/repositories/fixture",
                kg_provenance={"kg_backend": "graphdb"}, limit_candidates_values=[1, 3],
                functional_group_top_k=None, caderno_top_k=None, component_top_k=None, allowed_sinapi_classes=["INHI"],
            )
            processed = {}
            for k, row in kg_rows.items():
                assert row["status"] == "success", row["error"]
                processed[f"chain-kg/{k}"] = project(row["pipeline_result"][0])
            baseline_lists = {}
            for method in ("dense", "sparse", "hybrid"):
                for k in (1, 3):
                    from semantic_baseline.pipeline import _candidate_from_document, _class_filter_options
                    docs = index.similarity_search(target["text"], k=k, mode=method, deduplicate=True,
                                                   metadata_any_filters=_class_filter_options(["INHI"]))
                    native = [_candidate_from_document(doc, rank=i) for i, doc in enumerate(docs, start=1)]
                    baseline_lists[f"{method}/{k}"] = native
                    row = run_benchmark_chunk_item(
                        target, gold, model_key="gemini-3.1-flash-lite", experiment_id="diff", project_name=None,
                        retrieval_mode=method, top_k=k, collection_name="sinapi", qdrant_url="http://fixture.invalid",
                        dense_provider="fixture", dense_model="fixture", dense_vector_size=2, dense_base_url=None,
                        dense_api_key=None, sinapi_classes=["INHI"], disambiguation_mode="llm", disambiguation_top_k=1,
                        temperature=0, reasoning_effort=None, langfuse_enabled=False,
                        local_trace_enabled=False, precomputed_candidates=native,
                    )
                    assert row["status"] == "success", row["error"]
                    item = row["pipeline_result"][0]
                    processed[f"{method}/{k}"] = {"candidates": item["candidates"], "decision": item["disambiguation"]}
            return {"processed": strip_instrumentation(processed), "queries": queries[:], "prompts": calls[:],
                    "qdrant_lists": baseline_lists}

        first = run_with_gold("123")
        second = run_with_gold("GOLD-ISOLATION-INVALID-FIXTURE")
        assert first == second
        assert all("GOLD-ISOLATION-INVALID-FIXTURE" not in p for _, p in second["prompts"])
        output.write_text(json.dumps(first, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    action(Path(sys.argv[1]))
