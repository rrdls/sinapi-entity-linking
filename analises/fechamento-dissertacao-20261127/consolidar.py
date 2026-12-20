"""Recompute the final campaign from native predictions, then reconcile the publications."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
from statistics import mean, median
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from evaluation_kg.benchmark_artifacts import current_result
from evaluation_kg.evaluator import evaluate_single
from evaluation_kg.service_decisions import summarize_service_decisions
from chain_kg.graphdb_store import DEFAULT_CHAIN_KG_QUERY_ENDPOINT, KG_NS, GraphDBKGStore

DATA = ROOT / "dados-locais"
KS = (5, 10, 15, 20, 25)
ARMS = ("chain-kg", "hybrid", "dense", "sparse")
ORIGINS = ("memorial", "quantitativos")
MODELS = {
    "gemini": "gemini-3.1-flash-lite", "nano": "gpt-5.4-nano",
    "qwen": "qwen3.8-flash", "inkling": "inkling-2-mini",
}
STAGES = ("sinapi_class_hit", "functional_group_hit", "caderno_hit", "component_hit")
SOURCE = DATA / "pos-diagnostico-20261126/integral-entradas-revisadas.json"


def read(path):
    return json.loads(path.read_bytes())


def locations(model, arm, k):
    if model == "gemini":
        local = DATA / "campanha-gemini-20261126"
        publication = HERE.parent / "campanha-gemini-20261126"
        where = local if arm == "chain-kg" else ROOT / "src/semantic_baseline"
        variant = f"gemini-medium-final-{arm}-k{k}"
    else:
        local = DATA / "campanha-modelos-20261126" / model
        publication = HERE.parent / "campanha-modelos-20261126" / model
        where = local / ("chain-kg" if arm == "chain-kg" else "baseline")
        variant = f"final-20261126-{arm}-k{k}"
    return where / f"results/30-obras-{MODELS[model]}-{variant}", publication, local


def graph_routes(campaign_manifest):
    store = GraphDBKGStore(DEFAULT_CHAIN_KG_QUERY_ENDPOINT)
    provenance = store.snapshot_provenance(campaign_manifest["classes"])
    assert provenance["kg_snapshot_sha256"] == campaign_manifest["graphdb"]["kg_snapshot_sha256"]
    result = defaultdict(set)
    query = f"""
PREFIX kg: <{KG_NS}>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT DISTINCT ?code ?class ?group ?book ?normalized ?original WHERE {{
  ?service a kg:ServicoSinapi ; kg:codigoSinapi ?code ; kg:pertenceAoCaderno ?caderno ; kg:COMPONENTE ?comp .
  ?caderno kg:cadernoId ?book .
  ?comp rdfs:label ?original .
  OPTIONAL {{ ?comp kg:normalizadoComo/rdfs:label ?normalized }}
  OPTIONAL {{ ?service kg:pertenceAGrupoFuncional/kg:grupoFuncionalId ?group }}
  {{ ?service kg:classeSinapiCodigo ?class }}
  UNION {{ ?service kg:pertenceAClasseSinapi/kg:classeSinapiCodigo ?class }}
}}
"""
    for row in store._select(query):
        code, cls, grp, book, norm, raw = (row.get(key, {}).get("value") for key in
                                           ("code", "class", "group", "book", "normalized", "original"))
        if cls in campaign_manifest["classes"]:
            result[code].add((code, cls, grp, book, norm or raw))
    return result


def path_loss(raw, acceptable, catalogue):
    item, = raw["pipeline_result"]
    paths = set().union(*(catalogue[code] for code in acceptable))
    if not paths:
        return "sem caminho no catálogo"
    classes = {c["codigo"] for c in (item.get("sinapi_classification") or {}).get("classes", [])}
    groups = {(g["classe"], g["grupo_funcional_id"])
              for g in (item.get("functional_group_classification") or {}).get("groups", [])}
    books = {(b["classe"], b["grupo_funcional_id"], b["caderno"])
             for b in (item.get("caderno_classification") or {}).get("items", [])}
    branches = {(b.get("grupo_funcional_id"), b["caderno"], b["normalized_component"]): b
                for b in item.get("component_branches", [])}
    for label, match in (
        ("classe", lambda r: r[1] in classes),
        ("grupo", lambda r: r[1:3] in groups),
        ("caderno", lambda r: r[1:4] in books),
        ("componente", lambda r: r[2:] in branches),
    ):
        paths = {route for route in paths if match(route)}
        if not paths:
            return label
    if any(str(c["codigo_sinapi"]) in acceptable for b in branches.values() for c in b["candidates"]):
        return "corte global"
    if any(str(c["code"]) in acceptable for b in branches.values()
           for c in b.get("excluded_attribute_conflicts", [])):
        return "conflito de atributos observado"
    return "recuperação anterior ao pool global"


def pair(left, right, ids, left_only="só grafo", right_only="só comparador"):
    return dict(Counter(
        ("ambos" if left[i] else right_only) if right[i]
        else (left_only if left[i] else "nenhum") for i in ids
    ))


def consolidate():
    dataset = read(SOURCE)
    rows = {r["chunk"]["chunk_id"]: r for r in dataset["rows"]}
    gold = {i: r["gold"]["gold_items"] for i, r in rows.items()}
    unresolved = set(dataset["gold_revision"]["unresolved_ids"])
    origins = {o: {i for i, r in rows.items() if r["chunk"]["input_origin"] == o} for o in ORIGINS}
    subsets = {"total": set(rows), **origins, "gold_sem_pendencias": set(rows) - unresolved}
    expected = locations("gemini", "chain-kg", 15)[2] / "manifest.json"
    reference = read(expected)
    assert reference["input_sha256"] == sha256(SOURCE.read_bytes()).hexdigest()
    catalogue = graph_routes(reference)
    lengths = {i: len(re.findall(r"[\w]+", r["chunk"]["text"], flags=re.UNICODE)) for i, r in rows.items()}
    lengths_summary = {o: dict(min=min(lengths[i] for i in ids),
                              median=median(lengths[i] for i in ids),
                              max=max(lengths[i] for i in ids)) for o, ids in origins.items()}
    project_ids = {r["project"] for r in rows.values()}
    pools_by_project = {p: {i for i, r in rows.items() if r["project"] == p} for p in project_ids}
    result = dict(corpus=dict(n=len(rows), projects=len(project_ids), origins=lengths_summary,
                              pending_by_origin={o: len(ids & unresolved) for o, ids in origins.items()},
                              by_class=dict(Counter(g[0]["gold_classification"]["classe_sinapi"] for g in gold.values()))),
                  conditions={}, contrast={}, diagnosis={}, sources={}, budget={})
    gemini_kg_20 = None
    for model, k in product(MODELS, KS):
        matches = {}
        for arm in ARMS:
            folder, published, local = locations(model, arm, k)
            assert all(read(local / "manifest.json")[name] == reference[name] for name in
                       ("input_sha256", "graphdb", "qdrant", "classes", "code_sha256", "k", "disambiguation_top_k"))
            plan = read(folder / "manifest.json")
            assert plan["final_top_k"] == 1 and plan["inputs"].keys() == rows.keys()
            saved = read(folder / "report.json")
            assert saved["missing_queries"] == saved["execution_errors"] == 0
            compact_path = published / "resumo.json"
            compact = read(compact_path)
            reported = compact["arms"][arm][str(k)]
            result["sources"][str(compact_path.relative_to(ROOT))] = sha256(compact_path.read_bytes()).hexdigest()
            result["budget"][model] = compact["budget"]
            reports = {}
            raw = []
            for identifier, entry in plan["inputs"].items():
                row = current_result(folder / f"{identifier}.json", identifier, entry)
                assert row and row["status"] == "success" and row["gold_items"] == gold[identifier]
                raw.append(row)
                reports[identifier] = evaluate_single(row, semantic_baseline=arm != "chain-kg")
            service = summarize_service_decisions(raw, gold)
            assert service == saved["service_decisions"]
            assert reports == {v["query_id"]: v for v in saved["per_query"]}
            assert reported["native_summary"] == saved["summary"]
            states = {v["query_id"]: v["outcome"] for v in service["per_service"]}
            hits = {i: outcome == "correct" for i, outcome in states.items()}
            recall = {i: bool(v["candidate_recall"]["hits"]) for i, v in reports.items()}
            assert not any(hits[i] and not recall[i] for i in rows)
            if (model, arm, k) == ("gemini", "chain-kg", 20):
                gemini_kg_20 = (recall, hits)
            if (model, arm, k) == ("gemini", "chain-kg", 25):
                recall_20, hits_20 = gemini_kg_20
                result["gemini_kg_20_vs_25"] = {
                    "candidate_availability": pair(recall_20, recall, rows, "só k=20", "só k=25"),
                    "final_correctness": pair(hits_20, hits, rows, "só k=20", "só k=25"),
                    "lost_with_availability_at_both": sum(
                        hits_20[i] and not hits[i] and recall_20[i] and recall[i] for i in rows
                    ),
                    "gained_with_availability_at_both": sum(
                        hits[i] and not hits_20[i] and recall_20[i] and recall[i] for i in rows
                    ),
                }
            matches[arm] = hits
            group_stats = {}
            for label, ids in subsets.items():
                counts = Counter(states[i] for i in ids)
                original = reported["summary_by_origin_and_sensitivity"][label]
                assert original["decisions"] == dict(counts)
                assert original["candidate_hits"] == sum(recall[i] for i in ids)
                group_stats[label] = dict(n=len(ids), counts=dict(counts),
                                          candidate_hits=original["candidate_hits"])
            result["conditions"][f"{model}/{k}/{arm}"] = group_stats
            if k == 15:
                group_stats["tokens"] = saved["summary"]["token_usage"]
                group_stats["by_route"] = [
                    dict(origin=o, project=p, n=len(ids),
                         correct=sum(hits[i] for i in ids), candidate_hits=sum(recall[i] for i in ids))
                    for o, p in product(ORIGINS, sorted(project_ids))
                    if (ids := origins[o] & pools_by_project[p])
                ]
                if arm == "chain-kg":
                    aggregate = saved["summary"]
                    loss = {}
                    for row in raw:
                        i = row["chunk_id"]
                        if not hits[i]:
                            codes = {str(c["code"]) for c in gold[i][0]["gold_disambiguation"]}
                            loss[i] = "decisão final" if recall[i] else path_loss(row, codes, catalogue)
                    result["diagnosis"][model] = dict(
                        native={s: aggregate[s] for s in (*STAGES, "extraction", "extraction_component_top1")},
                        loss_counts=dict(Counter(loss.values())),
                        examples={s: [i for i in sorted(loss) if loss[i] == s][:3] for s in sorted(set(loss.values()))},
                    )
            print(model, k, arm, len(raw), flush=True)
        for arm in ARMS[1:]:
            diff = {i: int(matches["chain-kg"][i]) - int(matches[arm][i]) for i in rows}
            contrast = {name: pair(matches["chain-kg"], matches[arm], ids) for name, ids in subsets.items()}
            if k == 15:
                for o, ids in origins.items():
                    cut = lengths_summary[o]["median"]
                    project_sets = [ids & v for v in pools_by_project.values() if ids & v]
                    contrast[f"{o}_length"] = {
                        name: dict(n=len(part), corrected_difference=sum(diff[i] for i in part))
                        for name, part in (("até a mediana", {i for i in ids if lengths[i] <= cut}),
                                           ("acima da mediana", {i for i in ids if lengths[i] > cut}))
                    }
                    contrast[f"{o}_macro"] = dict(
                        n_projects=len(project_sets),
                        mean_difference=mean(sum(diff[i] for i in s) / len(s) for s in project_sets),
                        positive_projects=sum(sum(diff[i] for i in s) > 0 for s in project_sets),
                        negative_projects=sum(sum(diff[i] for i in s) < 0 for s in project_sets),
                    )
            result["contrast"][f"{model}/{k}/{arm}"] = contrast
    result["sources"][str(SOURCE.relative_to(ROOT))] = reference["input_sha256"]
    result["catalogue_snapshot"] = reference["graphdb"]["kg_snapshot_sha256"]
    return result


if __name__ == "__main__":
    (HERE / "dados-consolidados.json").write_text(json.dumps(consolidate(), ensure_ascii=False, indent=2) + "\n")
