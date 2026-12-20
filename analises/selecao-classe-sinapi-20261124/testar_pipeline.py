"""Executar o Chain KG em dois braços isolados nos serviços da reserva anterior."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import copy
from functools import cache
import json
from pathlib import Path
import random
import sys
from threading import local
from unittest.mock import patch

import httpx
from dotenv import load_dotenv
from rdflib import RDF

import experimento as exp
from chain_kg import benchmark_runner, stage_diagnostics as diag
from chain_kg.kg_store import KG, slugify
from evaluation_kg.service_decisions import summarize_service_decisions
from shared_extraction.extractor import exclusive_lock

WORK = exp.WORK / "pipeline-pareada"
REPORT = exp.HERE / "resultado-pipeline-pareada.json"
ARMS = ("original", "catalogo")
OUTPUT_LIMIT = 8192
SETTINGS = dict(kg_path=exp.KG, kg_backend="local", graphdb_endpoint="", limit_candidates=15,
                functional_group_top_k=None, caderno_top_k=None, component_top_k=None,
                allowed_sinapi_classes=list(exp.CLASSES), temperature=0, reasoning_effort="medium",
                disambiguation_mode="llm", disambiguation_top_k=1, langfuse_enabled=False,
                local_trace_enabled=True, model_key=diag.MODEL)


def inputs():
    plan = exp.load(exp.WORK / "planejamento.json")
    for name, digest in plan["source_sha256"].items():
        assert exp.digest(exp.ROOT / name) == digest, name
    cases = {r["id"]: r for r in plan["cases"] if r["split"] == "reserva"}
    assert len(cases) == 43 and len({r["project"] for r in cases.values()}) == 10
    source = {r["chunk"]["chunk_id"]: r for r in exp.load(exp.INPUT)["rows"]}
    for key, case in cases.items():
        assert (source[key]["chunk"]["text"].strip(), source[key]["project"]) == (case["text"], case["project"])
        assert source[key]["historic_provider"] == "OpenAI"
        assert len(source[key]["gold"]["gold_items"]) == 1
    return plan, cases, source


class ServiceScan:
    """Conservar a ordem RDF, visitando só serviços do caderno/componente da consulta."""

    def __init__(self, graph, services):
        self.graph = graph
        self.services = services

    def subjects(self, predicate, target):
        if (predicate, target) == (RDF.type, KG.ServicoSinapi):
            return iter(self.services)
        return self.graph.subjects(predicate, target)

    def __getattr__(self, name):
        return getattr(self.graph, name)


def index_search(store):
    graph = store.graph
    services_by_pair = defaultdict(list)
    for service in graph.subjects(RDF.type, KG.ServicoSinapi):
        component = graph.value(service, KG.COMPONENTE)
        book = graph.value(service, KG.pertenceAoCaderno)
        if component is not None and book is not None:
            label = store._label(graph, component)
            book_id = store._literal(graph, book, KG.cadernoId) or store._label(graph, book)
            services_by_pair[slugify(book_id), slugify(label)].append(service)
    native_search = type(store).search_services

    def search(*, caderno, componente, **kwargs):
        view = copy(store)
        view.graph = ServiceScan(graph, services_by_pair.get((slugify(caderno), slugify(componente)), ()))
        return native_search(view, caderno=caderno, componente=componente, **kwargs)

    # All indexed rows were partitioned with the same comparisons and order as the native scan.
    # Cross-check nonempty sample buckets using the native method before any new inference.
    samples = list(services_by_pair.values())
    stride = max(1, len(samples) // 11)
    for sample in samples[::stride]:
        service = sample[0]
        book = graph.value(service, KG.pertenceAoCaderno)
        component = graph.value(service, KG.COMPONENTE)
        caderno = store._literal(graph, book, KG.cadernoId) or store._label(graph, book)
        arguments = dict(caderno=caderno, componente=store._label(graph, component), attributes={}, limit=None)
        assert search(**arguments) == native_search(store, **arguments), arguments
    store.search_services = search


class ResumableCalls(diag.OpenAIGuard):
    """Reproduzir respostas confirmadas somente para requisições idênticas."""

    def __init__(self, folder, model_key):
        super().__init__(folder, ceiling=sys.float_info.max, max_calls=sys.maxsize, model_key=model_key)
        self.saved_calls = len(self.calls)
        self.replayed = 0

    def handle_request(self, request):
        if self.replayed < self.saved_calls:
            call = self.calls[self.replayed]
            path = self.root / "http" / f'{call["index"]:04d}'
            assert call["finish_reasons"] == ["stop"]
            assert json.loads(request.content) == exp.load(path.with_name(path.name + "-request.json"))
            self.replayed += 1
            return httpx.Response(200, json=exp.load(path.with_name(path.name + "-response.json")))
        return super().handle_request(request)


def execute(workers, *, prepared=None, arms=ARMS):
    plan, cases, source = inputs() if prepared is None else prepared
    store = exp.p.build_store(kg_backend="local", kg_path=exp.KG)
    index_search(store)
    formatter = exp.p._format_sinapi_class_context
    factory = exp.p.get_llm
    state = local()
    diag.MAX_TOKENS = OUTPUT_LIMIT
    model_key = SETTINGS["model_key"]
    model_name = diag.DIAGNOSTIC_MODELS[model_key][0]
    fixture = dict(frozen_plan_sha256=exp.digest(exp.WORK / "planejamento.json"),
                   code_sha256=exp.digest(Path(__file__)), model=model_name, output_limit=OUTPUT_LIMIT,
                   exact_indexed_search=True,
                   settings={**SETTINGS, "kg_path": str(exp.KG.relative_to(exp.ROOT))})
    if prepared is not None:
        fixture["requested"] = dict(arms=list(arms), ids=sorted(cases))
    frozen = WORK / "execucao.json"
    if frozen.exists():
        assert exp.load(frozen) == fixture
    else:
        diag.save(frozen, fixture)

    def context(classes):
        assert set(classes) == set(exp.CLASSES)
        assert formatter(classes) == plan["contexts"]["original"]
        return plan["contexts"][state.arm]

    def shared_store(*, kg_backend, kg_path, graphdb_endpoint):
        assert kg_backend == "local" and Path(kg_path) == exp.KG
        return store

    def run(key, arm):
        state.arm = arm
        entry = source[key]
        folder = WORK / "casos" / arm / key
        result_path = folder / "resultado.json"
        if result_path.exists():
            return exp.load(result_path)["status"]
        guard = ResumableCalls(folder, model_key)
        guard.context = dict(chunk_id=key, arm=arm)
        with httpx.Client(transport=guard, timeout=150) as client:
            state.factory = diag.direct_factory(factory, client, expected_model_key=model_key)
            with exp.focused_service_input(entry["chunk"]["text"]):
                result = benchmark_runner.run_benchmark_chunk_item(
                    entry["chunk"], entry["gold"], experiment_id=arm, project_name=entry["project"],
                    **SETTINGS,
                )
        result["arm"] = arm
        assert guard.replayed == guard.saved_calls
        if guard.calls:
            first = exp.load(folder / "http/0001-request.json")
            assert first["messages"] == [dict(role="user", content=exp.prompt(plan, arm, cases[key]))]
        diag.save(result_path, result)
        if result["status"] != "success":
            print(f"FALHA {arm} {key}", flush=True)
        return result["status"]

    load_dotenv(exp.ROOT / ".env")
    pairs = [(key, arm) for key in cases for arm in arms]
    random.Random(exp.SEED).shuffle(pairs)
    with (exclusive_lock(WORK / "execucao.lock"),
          patch.object(exp.p, "build_store", shared_store),
          patch.object(exp.p, "_format_sinapi_class_context", context),
          patch.object(exp.p, "_component_catalog_context", cache(exp.p._component_catalog_context)),
          patch.object(exp.p, "get_llm", lambda model_key, **kwargs: state.factory(model_key, **kwargs)),
          patch.object(benchmark_runner, "TRACES_DIR", WORK / "traces")):
        key, arm = pairs.pop()
        status = run(key, arm)
        if status != "success":
            raise RuntimeError("A primeira execução falhou. Verifique o resultado local.")
        with ThreadPoolExecutor(max_workers=workers) as pool:
            tasks = [pool.submit(run, *pair) for pair in pairs]
            for n, task in enumerate(as_completed(tasks), 2):
                task.result()
                if n % 10 == 0 or n == len(pairs) + 1:
                    print(f"PROGRESSO {n}/{len(pairs) + 1}", flush=True)


def examine(item, paths):
    classes = [x["codigo"] for x in (item.get("sinapi_classification") or {}).get("classes", [])]
    groups = {(x["classe"], x["grupo_funcional_id"])
              for x in (item.get("functional_group_classification") or {}).get("groups", [])}
    books = {(x["classe"], x["grupo_funcional_id"], x["caderno"])
             for x in (item.get("caderno_classification") or {}).get("items", [])}
    components = {(x["grupo_funcional_id"], x["caderno"], x["componente"])
                  for x in item.get("component_branches", [])}
    pool = [str(x["codigo_sinapi"]) for x in item.get("candidates", [])]
    assert len(pool) <= 15
    eligible_classes = {x[1] for x in paths}
    assert eligible_classes
    class_hit = bool(set(classes) & eligible_classes)
    pool_hit = bool(set(pool) & {x[0] for x in paths})
    class_paths = [x for x in paths if x[1] in classes]
    group_paths = [x for x in class_paths if x[1:3] in groups]
    book_paths = [x for x in group_paths if x[1:4] in books]
    component_paths = [x for x in book_paths if x[2:5] in components]
    first_loss = next((name for name, hits in [
        ("classe", class_paths), ("grupo", group_paths), ("caderno", book_paths),
        ("componente", component_paths), ("recuperacao", pool_hit),
    ] if not hits), "codigo_aceito_disponivel")
    return dict(classes=classes, class_hit=class_hit, candidate_codes=pool,
                pool_hit=pool_hit, first_route_loss=first_loss, stopped_at=item.get("failure_stage"))


def summarize():
    plan, cases, source = inputs()
    config = exp.load(WORK / "execucao.json")
    expected_snapshot = diag.DIAGNOSTIC_MODELS[SETTINGS["model_key"]][1]
    results = {}
    for arm in ARMS:
        results[arm] = [exp.load(WORK / "casos" / arm / key / "resultado.json") for key in cases]
    for rows in results.values():
        assert len(rows) == 43 and all(r["status"] == "success" for r in rows)
    gold = {key: source[key]["gold"]["gold_items"] for key in cases}
    reports = {arm: summarize_service_decisions(rows, gold) for arm, rows in results.items()}
    decisions = {arm: {r["query_id"]: r for r in value["per_service"]} for arm, value in reports.items()}
    catalogue = defaultdict(set)
    for doc in exp.build_chain_kg_service_documents(exp.KG):
        m = doc.metadata
        code = str(m["codigo_sinapi"])
        for cls in m["classe_sinapi"]:
            catalogue[code].add((code, cls, m["grupo_funcional_id"], m["caderno"],
                                 m["normalized_component"] or m["componente"]))
    observations = {}
    spending = Counter()
    for arm, rows in results.items():
        for row in rows:
            key = row["chunk_id"]
            assert row["gold_items"] == gold[key]
            paths = set().union(*(catalogue[str(x["code"])] for x in gold[key][0]["gold_disambiguation"]))
            assert set(cases[key]["expected"]) == {x[1] for x in paths if x[1] in exp.CLASSES}
            item, = row["pipeline_result"]
            folder = WORK / "casos" / arm / key
            trace = exp.load(Path(row["trace"]["path"]))
            assert trace["status"] == "success" and trace["steps"][0]["step"] == "classification_sinapi_class"
            assert trace["steps"][0]["prompt"] == exp.prompt(plan, arm, cases[key])
            ledger = exp.load(folder / "ledger.json")
            assert len(ledger["calls"]) == len(trace["steps"])
            for call in ledger["calls"]:
                assert call["state"] == "confirmed" and call["response_model"] == expected_snapshot
                assert call["finish_reasons"] == ["stop"]
                spending[arm] += call["estimated_usd"]
            observations[key, arm] = dict(**examine(item, paths), **decisions[arm][key],
                                          result_sha256=exp.digest(folder / "resultado.json"),
                                          trace_sha256=exp.digest(Path(row["trace"]["path"])),
                                          ledger_sha256=exp.digest(folder / "ledger.json"),
                                          calls=len(ledger["calls"]))
    summary = {}
    entries = []
    for key, case in cases.items():
        pair = {arm: observations[key, arm] for arm in ARMS}
        metrics = {"classe": [d["class_hit"] for d in pair.values()],
                   "candidatos": [d["pool_hit"] for d in pair.values()],
                   "codigo_final": [d["outcome"] == "correct" for d in pair.values()]}
        for cohort in ("total", case["stratum"], case["origin"]):
            totals = summary.setdefault(cohort, defaultdict(Counter))
            for name, (before, after) in metrics.items():
                totals[name].update(n=1, original=int(before), catalogo=int(after),
                                    gains=int(after and not before), losses=int(before and not after))
        entries.append(dict(id=key, project=case["project"], origin=case["origin"],
                            stratum=case["stratum"], expected_classes=case["expected"], arms=pair))
    assert len(observations) == 86
    diag.save(REPORT, dict(config=config, services=43, projects=10, holdout_previously_used=True,
                          historical_ordering=True, only_prompt_delta="familias_catalogo",
                          outcomes={arm: value["summary"] for arm, value in reports.items()}, summary=summary,
                          provider_calls={arm: sum(r["calls"] for (key, a), r in observations.items() if a == arm)
                                          for arm in ARMS},
                          estimated_usd={k: round(v, 6) for k, v in spending.items()}, cases=entries))
    for name, metrics in summary.items():
        print(name, {key: dict(value) for key, value in metrics.items()})
    print({arm: value["summary"] for arm, value in reports.items()}, dict(spending))


def select_model(model):
    global WORK, REPORT
    if model == "mini":
        SETTINGS["model_key"] = "gpt-5.4-mini-openai"
        WORK = exp.WORK / "pipeline-pareada-mini"
        REPORT = exp.HERE / "resultado-pipeline-pareada-mini.json"


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("phase", choices=("run", "summary"))
    cli.add_argument("--workers", type=int, default=10)
    cli.add_argument("--model", choices=("nano", "mini"), default="nano")
    args = cli.parse_args()
    select_model(args.model)
    if args.phase == "run":
        execute(args.workers)
    else:
        summarize()
