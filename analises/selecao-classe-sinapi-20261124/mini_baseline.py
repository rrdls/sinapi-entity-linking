"""Baseline híbrida com mini medium, pareada aos 754 serviços executados no Chain KG."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import random
from statistics import mean
import sys
from threading import local
from unittest.mock import patch

import httpx
from dotenv import load_dotenv

import experimento as exp
import mini_campanha as chain
from testar_pipeline import OUTPUT_LIMIT, ResumableCalls
from chain_kg import stage_diagnostics as diag
from evaluation_kg.service_decisions import summarize_service_decisions
from semantic_baseline import benchmark_runner, pipeline
from shared_extraction.extractor import exclusive_lock

WORK = exp.WORK / "baseline-mini-original"
REPORT = exp.HERE / "resultado-baseline-mini.json"
MODEL = "gpt-5.4-mini-openai"
SNAPSHOT = diag.DIAGNOSTIC_MODELS[MODEL][1]
RETRIEVAL = dict(
    collection_name="betim-pilot-sinapi-20261117", qdrant_url="http://localhost:6333",
    dense_provider="ollama", dense_model="qwen3-embedding:0.6b", dense_vector_size=1024,
    dense_base_url="http://localhost:11434", retrieval_mode="hybrid", top_k=15,
    sinapi_classes=list(exp.CLASSES),
)
CONFIG = dict(**RETRIEVAL, dense_api_key=None, disambiguation_mode="llm", disambiguation_top_k=1,
              temperature=0, reasoning_effort="medium", langfuse_enabled=False,
              local_trace_enabled=True, model_key=MODEL)


def setup():
    _, _, source, cases, _ = chain.campaign()
    chain_report = exp.load(chain.REPORT)
    assert chain_report["config"]["chunks_sha256"] == exp.digest(exp.INPUT)
    assert chain_report["config"]["model_snapshot"] == SNAPSHOT
    assert chain_report["config"]["settings"]["allowed_sinapi_classes"] == list(exp.CLASSES)
    assert chain_report["config"]["settings"]["limit_candidates"] == 15
    assert chain_report["config"]["settings"]["disambiguation_top_k"] == 1
    assert chain_report["config"]["settings"]["reasoning_effort"] == "medium"
    assert len(chain_report["cases"]) == 754
    assert {r["id"] for r in chain_report["cases"]} == cases.keys()
    return source, cases, chain_report


def prepare():
    source, cases, _ = setup()
    traces = {}
    held = {key for key, r in cases.items() if r["historic_provider"] == "OpenRouter"}
    roots = (
        exp.ROOT / "dados-locais/curadoria-memoriais-campanha-20261123",
        exp.ROOT / "dados-locais/experimentos-sudeste-por-servico",
    )
    for root in roots:
        for path in sorted(root.rglob("*.json")):
            key = path.stem
            if "traces" not in path.parts or "baseline" not in path.parts or key not in cases or key in held:
                continue
            trace = exp.load(path)
            assert trace["status"] == "success"
            retrieval, rerank = trace["steps"]
            assert retrieval["prompt"] == cases[key]["text"] and retrieval["step"] == "retrieval_qdrant"
            assert rerank["step"] == "llm_rerank"
            assert all(trace["metadata"][k] == v for k, v in RETRIEVAL.items() if k != "dense_base_url")
            candidates = retrieval["output"]["candidates"]
            if key in traces:
                assert traces[key]["candidates"] == candidates
                assert traces[key]["original_rerank_prompt_sha256"] == exp.sha256(rerank["prompt"].encode()).hexdigest()
            traces[key] = dict(origin="historical_qdrant_trace", source=str(path.relative_to(exp.ROOT)),
                               source_sha256=exp.digest(path), candidates=candidates,
                               original_rerank_prompt_sha256=exp.sha256(rerank["prompt"].encode()).hexdigest())
    assert len(traces) == 717 and len(held) == 37 and traces.keys() | held == cases.keys()

    # Verify all metadata in the active collection against the frozen KG before querying Grão Mogol.
    sys.path.insert(0, str(exp.ROOT / "analises/experimentos-sudeste-por-servico"))
    from rodar import catalog_preflight

    catalog = catalog_preflight()
    assert all(str(c["code"]) in catalog for r in source.values()
               for c in r["gold"]["gold_items"][0]["gold_disambiguation"])
    for key in sorted(held):
        candidates = pipeline.retrieve_candidates(cases[key]["text"], **RETRIEVAL, dense_api_key=None)
        traces[key] = dict(origin="qdrant_hybrid_rerun_11_classes", candidates=candidates)
    for key, record in traces.items():
        cs = record["candidates"]
        assert 0 < len({r["code"] for r in cs}) == len(cs) <= RETRIEVAL["top_k"], key
        assert [r["rank"] for r in cs] == list(range(1, len(cs) + 1)), key
        assert all(set(r["classe_sinapi"]) & set(exp.CLASSES) for r in cs), key
    diag.save(WORK / "recuperacao.json", dict(
        chunks_sha256=exp.digest(exp.INPUT), kg_sha256=exp.digest(exp.KG),
        expected_chain_report_sha256=exp.digest(chain.REPORT), config=CONFIG,
        catalog_codes=len(catalog), cases=traces,
    ))
    print("Congelei 717 listas históricas e 37 listas híbridas com 11 classes.", flush=True)


def frozen_inputs():
    source, cases, chain_report = setup()
    frozen = exp.load(WORK / "recuperacao.json")
    assert frozen["expected_chain_report_sha256"] == exp.digest(chain.REPORT)
    assert frozen["chunks_sha256"] == exp.digest(exp.INPUT) and frozen["kg_sha256"] == exp.digest(exp.KG)
    assert frozen["config"] == CONFIG and frozen["cases"].keys() == cases.keys()
    return source, cases, chain_report, frozen["cases"]


def execute(workers):
    source, cases, _, retrievals = frozen_inputs()
    load_dotenv(exp.ROOT / ".env")
    state = local()
    native_factory = pipeline.get_llm
    diag.MAX_TOKENS = OUTPUT_LIMIT

    def factory(model_key, **kwargs):
        llm = state.factory(model_key, **kwargs)
        llm.root_client.timeout = httpx.Timeout(120)
        return llm

    def run(key):
        folder = WORK / "resultados" / key
        result_path = folder / "resultado.json"
        if result_path.exists():
            return exp.load(result_path)["status"]
        item = source[key]
        candidates = retrievals[key]["candidates"]
        guard = ResumableCalls(folder, MODEL)
        guard.context = dict(chunk_id=key, arm="baseline")
        with httpx.Client(transport=guard, timeout=120) as client:
            state.factory = diag.direct_factory(native_factory, client, expected_model_key=MODEL)
            with exp.focused_service_input(item["chunk"]["text"]):
                result = benchmark_runner.run_benchmark_chunk_item(
                    item["chunk"], item["gold"], experiment_id="baseline-mini-754",
                    project_name=item["project"], precomputed_candidates=candidates, **CONFIG,
                )
        assert guard.replayed == guard.saved_calls
        diag.save(result_path, result)
        if result["status"] != "success":
            print(f"FALHA {key}: {result['error']}", flush=True)
        return result["status"]

    keys = sorted(cases)
    random.Random(exp.SEED).shuffle(keys)
    with (exclusive_lock(WORK / "execucao.lock"),
          patch.object(pipeline, "get_llm", factory),
          patch.object(benchmark_runner, "TRACES_DIR", WORK / "traces")):
        assert run(keys.pop()) == "success"
        with ThreadPoolExecutor(max_workers=workers) as pool:
            tasks = [pool.submit(run, key) for key in keys]
            for count, task in enumerate(as_completed(tasks), 2):
                task.result()
                if count % 25 == 0 or count == 754:
                    print(f"PROGRESSO {count}/754", flush=True)


def summary():
    source, cases, other, retrievals = frozen_inputs()
    chain_rows = {r["id"]: r for r in other["cases"]}
    gold = {k: v["gold"]["gold_items"] for k, v in source.items()}
    rows = []
    per_service = {}
    for key, record in cases.items():
        folder = WORK / "resultados" / key
        path = folder / "resultado.json"
        row = exp.load(path)
        assert row["chunk_id"] == key and row["status"] == "success" and row["gold_items"] == gold[key]
        assert row["model_key"] == MODEL and row["reasoning_effort"] == "medium"
        assert row["sinapi_classes"] == list(exp.CLASSES) and row["top_k"] == 15 and row["disambiguation_top_k"] == 1
        trace_path = Path(row["trace"]["path"])
        trace = exp.load(trace_path)
        first, second = trace["steps"]
        assert first["step"] == "retrieval_qdrant" and first["prompt"] == record["text"]
        assert second["step"] == "llm_rerank"
        retrieval = retrievals[key]
        if "original_rerank_prompt_sha256" in retrieval:
            assert exp.sha256(second["prompt"].encode()).hexdigest() == retrieval["original_rerank_prompt_sha256"], key
        assert first["output"]["candidates"] == retrieval["candidates"]
        ledger_path = folder / "ledger.json"
        call, = exp.load(ledger_path)["calls"]
        wire = exp.load(folder / "http/0001-request.json")
        assert call["context"] == dict(chunk_id=key, arm="baseline")
        assert call["state"] == "confirmed" and call["response_model"] == SNAPSHOT and call["finish_reasons"] == ["stop"]
        assert wire["max_completion_tokens"] == OUTPUT_LIMIT and wire["reasoning_effort"] == "medium"
        assert wire["messages"] == [dict(role="user", content=second["prompt"])]
        item, = row["pipeline_result"]
        pool = [str(c["code"]) for c in item["candidates"]]
        assert pool == [c["code"] for c in retrieval["candidates"]]
        chain_row = chain_rows[key]
        assert set(chain_row["gold_codes"]) == {str(x["code"]) for x in gold[key][0]["gold_disambiguation"]}
        per_service[key] = dict(
            id=key, project=record["project"], origin=record["origin"], region=source[key]["region"],
            retrieval_source=retrieval["origin"], candidates=pool, gold_codes=chain_row["gold_codes"],
            baseline_pool_hit=bool(set(pool) & set(chain_row["gold_codes"])),
            chain_pool_hit=chain_row["pool_hit"], chain_outcome=chain_row["outcome"], chain_code=chain_row["code"],
            tokens=call["usage"]["total_tokens"], usd_estimate=call["estimated_usd"],
            raw_sha256=exp.digest(path), trace_sha256=exp.digest(trace_path), ledger_sha256=exp.digest(ledger_path),
        )
        rows.append(row)
    native = summarize_service_decisions(rows, gold)
    assert native["summary"]["invalid_output"] == native["summary"]["execution_error"] == 0
    groups = defaultdict(Counter)
    for decision in native["per_service"]:
        row = per_service[decision["query_id"]]
        row["baseline_outcome"] = decision["outcome"]
        row["baseline_code"] = decision["returned_code"]
        assert row["baseline_code"] is None or row["baseline_code"] in row["candidates"]
        before = row["baseline_outcome"] == "correct"
        after = row["chain_outcome"] == "correct"
        for group in ("all", *(f"{k}/{row[k]}" for k in ("origin", "region", "project", "retrieval_source"))):
            groups[group].update(n=1, baseline_correct=int(before), chain_correct=int(after),
                                 baseline_only=int(before and not after), chain_only=int(after and not before),
                                 both=int(before and after), neither=int(not before and not after),
                                 baseline_pool_hit=int(row["baseline_pool_hit"]),
                                 chain_pool_hit=int(row["chain_pool_hit"]),
                                 baseline_tokens=row["tokens"], baseline_usd_estimate=row["usd_estimate"])
    assert groups["all"]["n"] == 754 and groups["all"]["chain_correct"] == 604
    works = [value for label, value in groups.items() if label.startswith("project/")]
    assert len(works) == 30
    macro_project_accuracy = {
        method: mean(project[f"{method}_correct"] / project["n"] for project in works)
        for method in ("baseline", "chain")
    }
    diag.save(REPORT, dict(
        model_snapshot=SNAPSHOT, config=CONFIG, output_limit=OUTPUT_LIMIT, baseline_calls=754,
        macro_project_accuracy=macro_project_accuracy,
        chain_calls=other["summary"]["all"]["calls"], chain_tokens=other["summary"]["all"]["tokens"],
        chain_usd_estimate=other["summary"]["all"]["usd_estimate"],
        chain_report_sha256=exp.digest(chain.REPORT), frozen_retrieval_sha256=exp.digest(WORK / "recuperacao.json"),
        native_baseline=native["summary"], groups=groups, cases=list(per_service.values()),
    ))
    print("baseline", native["summary"])
    for group in ("all", "origin/memorial", "origin/quantitativos"):
        print(group, dict(groups[group]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("phase", choices=("prepare", "run", "summary"))
    cli.add_argument("--workers", type=int, default=24)
    a = cli.parse_args()
    if a.phase == "prepare":
        prepare()
    elif a.phase == "run":
        execute(a.workers)
    else:
        summary()
