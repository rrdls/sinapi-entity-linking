"""Sensibilidade pareada ao limite de candidatos com a configuração mini medium."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import cache
import json
import os
from pathlib import Path
import random
import sys
import time
from unittest.mock import patch

import httpx
from dotenv import load_dotenv
from qdrant_client.http.exceptions import ResponseHandlingException

import experimento as exp
import mini_baseline as baseline
import mini_campanha as chain
import testar_pipeline as pilot
from chain_kg import stage_diagnostics as diag
from disambiguation_prompt_common import apply_service_focus
from semantic_baseline import pipeline as semantic
from shared_extraction.extractor import exclusive_lock
from sinapi.qdrant_simple import QdrantSinapi, RetrievalMode

WORK = exp.WORK / "sensibilidade-mini"
REPORT = exp.HERE / "resultado-mini-sensibilidade.json"
LIMITS = (5, 10, 20, 25)
METHODS = ("baseline", "chain_kg")
SNAPSHOT = baseline.SNAPSHOT
MODEL = baseline.MODEL
HTTP = "https://api.openai.com/v1/chat/completions"


def wire_digest(body):
    return exp.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def chain_paths(report):
    paths = {}
    roots = [chain.PILOT, *(chain.ROOT / f"lote-{i}" for i in range(chain.SHARDS))]
    roots.extend(p.parent for p in (chain.ROOT / "recuperacoes").glob("*/tentativa-inicial.json"))
    for root in roots:
        for path in (root / "casos" / "original").glob("*/resultado.json"):
            assert path.parent.name not in paths
            paths[path.parent.name] = path
    assert len(paths) == 754 and paths.keys() == report.keys()
    return paths


def original_wire(folder, expected_step, row):
    trace = exp.load(Path(row["trace"]["path"]))
    assert trace["status"] == "success"
    steps = [s for s in trace["steps"] if s["step"] == expected_step]
    if not steps:
        return trace, None, None
    step, = steps
    ledger = exp.load(folder / "ledger.json")["calls"]
    provider_calls = [s for s in trace["steps"] if s["step"] != "retrieval_qdrant"]
    assert len(provider_calls) == len(ledger)
    record = ledger[provider_calls.index(step)]
    assert record["state"] == "confirmed" and record["response_model"] == SNAPSHOT
    prefix = folder / "http" / f'{record["index"]:04d}'
    body = exp.load(prefix.with_name(prefix.name + "-request.json"))
    response_path = prefix.with_name(prefix.name + "-response.json")
    assert body["messages"] == [dict(role="user", content=step["prompt"])]
    assert body["reasoning_effort"] == "medium" and body["max_completion_tokens"] == pilot.OUTPUT_LIMIT
    return trace, body, response_path


class CaptureFinal:
    def with_structured_output(self, schema):
        self.schema = schema
        return self

    def invoke(self, prompt, config=None):
        self.prompt = prompt
        return self.schema.model_validate({"candidates": []})


def chain_prompt(text, branches, candidates):
    if not candidates:
        return None
    capture = CaptureFinal()
    with patch.object(exp.p, "get_llm", return_value=capture), exp.focused_service_input(text):
        exp.p._disambiguate_class_component_candidates(
            product=exp.p.TextualProduct(product_text=text, source_excerpt=text),
            text=text, component_branches=branches, global_candidates=candidates,
            model_key=MODEL, temperature=0, reasoning_effort="medium", langfuse_enabled=False,
            disambiguation_mode="llm", disambiguation_top_k=1,
            token_usage_collector=None, trace_recorder=None,
        )
    return capture.prompt


def chain_inputs(item, trace):
    selected = (item.get("component_resolution") or {}).get("selected") or []
    steps = [s for s in trace["steps"] if s["step"] == "attribute_resolution"]
    assert len(selected) == len(steps)
    inputs = []
    for component, step in zip(selected, steps, strict=True):
        assert (component["caderno"], component["componente"]) == (
            step["metadata"]["caderno"], step["metadata"]["componente"],
        )
        attrs = {a["name"]: a["value"] for a in step["output"]["attributes"]
                 if a["value"] not in (None, "", "n/a")}
        inputs.append(dict(
            component_item=exp.p.ClassComponentResolutionCandidate.model_validate(component),
            attributes=attrs, attribute_rationale=step["output"]["rationale"],
        ))
    return inputs


def condition(k, candidates, prompt, body):
    codes = [str(candidate) for candidate in candidates]
    assert len(codes) == len(set(codes)) <= k
    assert bool(codes) == bool(prompt)
    if prompt:
        request = dict(body, messages=[dict(role="user", content=prompt)])
        return dict(pool=codes, wire=wire_digest(request), request=request)
    return dict(pool=[], wire=None)


def save_plan(method, entries, previous, manifest):
    # A reused decision must have the same service and exactly the same request JSON.
    requests = {}
    cases = {}
    references = {}
    for key, arms in entries.items():
        cases[key] = {}
        old_body, response_file = previous[key]
        for k, row in arms.items():
            request = row.pop("request", None)
            cases[key][str(k)] = row
            if request is None:
                continue
            wire = row["wire"]
            name = f"{key}--{wire}"
            if old_body == request:
                references[name] = dict(response=str(response_file.relative_to(exp.ROOT)),
                                        sha256=exp.digest(response_file))
            else:
                if name in requests:
                    assert requests[name] == request
                requests[name] = request
    values = (*LIMITS, 15) if method == "baseline" else LIMITS
    assert len(cases) == 754 and all(set(r) == {str(k) for k in values} for r in cases.values())
    diag.save(WORK / method / "plano.json", dict(
        method=method, k_values=values, cases=cases, requests=requests, references=references, manifest=manifest,
    ))
    print(method, len(requests), "chamadas novas planejadas", len(references), "reaproveitamentos distintos", flush=True)


def prepare_chain():
    _, _, _, cases, _ = chain.campaign()
    report = {r["id"]: r for r in exp.load(chain.REPORT)["cases"]}
    paths = chain_paths(report)
    store = exp.p.build_store(kg_backend="local", kg_path=exp.KG)
    pilot.index_search(store)
    previous, entries = {}, {}
    seen_15 = 0
    example_wire = None
    for key, path in paths.items():
        row = exp.load(path)
        assert exp.digest(path) == report[key]["raw_sha256"]
        trace, body, response = original_wire(path.parent, "global_disambiguation", row)
        if body:
            example_wire = body
            break
    assert example_wire
    for key, case in cases.items():
        path = paths[key]
        assert exp.digest(path) == report[key]["raw_sha256"]
        row = exp.load(path)
        item, = row["pipeline_result"]
        assert item["product_text"] == case["text"]
        trace, body, response_path = original_wire(path.parent, "global_disambiguation", row)
        previous[key] = (body, response_path)
        inputs = chain_inputs(item, trace)
        entries[key] = {}
        for k in (15, *LIMITS):
            branches, candidates, _ = exp.p._retrieve_class_component_branches(
                kg_store=store, retrieval_inputs=inputs, limit_candidates=k, product_text=case["text"],
            )
            codes = [c.codigo_sinapi for c in candidates]
            prompt = chain_prompt(case["text"], branches, candidates)
            if k == 15:
                assert [c.model_dump() for c in candidates] == item["candidates"], key
                assert codes == report[key]["pool"]
                assert prompt == (body["messages"][0]["content"] if body else None), key
                seen_15 += 1
            else:
                # If a k15 pool were empty, use the native schema of the same final stage.
                entries[key][k] = condition(k, codes, prompt, body or example_wire)
        if len(entries) % 100 == 0:
            print("Chain KG, listas reconstruídas:", len(entries), flush=True)
    assert seen_15 == 754
    save_plan("chain_kg", entries, previous, dict(
        reconstructed_k15=seen_15, source_sha256=exp.digest(chain.REPORT), kg_sha256=exp.digest(exp.KG),
        reuse_prefix="classificacao_grupo_caderno_componente_atributos",
    ))


def prepare_baseline(workers):
    _, cases, _, frozen = baseline.frozen_inputs()
    settings = {k: v for k, v in baseline.RETRIEVAL.items()
                if k not in ("dense_vector_size", "retrieval_mode", "top_k", "sinapi_classes")}
    settings["dense_size"] = baseline.RETRIEVAL["dense_vector_size"]
    store = QdrantSinapi(**settings)
    for embedding in (store.dense_embeddings, store.sparse_embeddings):
        object.__setattr__(embedding, "embed_query", cache(embedding.embed_query))
    vector_store = store._build_vector_store(RetrievalMode.HYBRID)
    store._build_vector_store = lambda mode: vector_store if mode == RetrievalMode.HYBRID else None
    root = baseline.WORK
    ret_project = exp.ROOT / "analises/experimentos-sudeste-por-servico"
    sys.path.insert(0, str(ret_project))
    from rodar import catalog_preflight

    catalog = catalog_preflight()
    cache_dir = WORK / "baseline" / "consultas"
    def retrieve(text, k):
        for attempt in range(5):
            try:
                return semantic.retrieve_candidates(text, **{**baseline.RETRIEVAL, "top_k": k}, dense_api_key=None)
            except (ResponseHandlingException, httpx.TransportError):
                if attempt == 4:
                    raise
                time.sleep(0.5 * (attempt + 1))

    def render(text, candidates):
        if not candidates:
            return None
        with exp.focused_service_input(text):
            return apply_service_focus(semantic.format_rerank_prompt(
                chunk_text=text, candidates=semantic._format_candidates_for_prompt(candidates),
                disambiguation_top_k=1,
            ))

    def query(case):
        key, text = case["id"], case["text"]
        path = root / "resultados" / key
        row = exp.load(path / "resultado.json")
        _, body, response_path = original_wire(path, "llm_rerank", row)
        assert body
        checkpoint = cache_dir / f"{key}.json"
        if checkpoint.exists():
            saved = exp.load(checkpoint)
            return key, {int(k): r for k, r in saved["arms"].items()}, (body, response_path), saved["matched"]
        arms = {}
        for k in (15, *LIMITS):
            candidates = retrieve(text, k)
            assert all(r["code"] in catalog and set(r["classe_sinapi"]) & set(exp.CLASSES) for r in candidates)
            arms[k] = condition(k, [r["code"] for r in candidates], render(text, candidates), body)
            if k == 15:
                reconstructed = candidates
        # Confirm the native formatter remains identical for the frozen comparator.
        original = render(text, frozen[key]["candidates"])
        assert original == body["messages"][0]["content"], key
        matched = reconstructed == frozen[key]["candidates"]
        diag.save(checkpoint, dict(arms=arms, matched=matched))
        return key, arms, (body, response_path), matched

    entries, previous = {}, {}
    initial_changes = []
    with patch.object(semantic, "QdrantSinapi", return_value=store), ThreadPoolExecutor(max_workers=workers) as pool:
        for n, task in enumerate(as_completed([pool.submit(query, r) for r in cases.values()]), 1):
            key, arms, history, matched = task.result()
            entries[key], previous[key] = arms, history
            if not matched:
                initial_changes.append(key)
            if n % 100 == 0:
                print("Baseline, buscas híbridas concluídas:", n, flush=True)
    # Keep the first completed native retrieval at each k, including the fresh k15 control.
    # Matching a previous list by retrying would condition the control on its historical output.
    save_plan("baseline", entries, previous, dict(
        reconstructed_k15_matches=754-len(initial_changes), k15_fresh_differences=sorted(initial_changes),
        source_sha256=exp.digest(baseline.REPORT), catalog_count=len(catalog),
        retrieval=baseline.RETRIEVAL, independently_retrieved_k_values=(*LIMITS, 15),
    ))


def execute(method, workers):
    plan = exp.load(WORK / method / "plano.json")
    root = WORK / method
    load_dotenv(exp.ROOT / ".env")
    names = sorted(plan["requests"])
    random.Random(exp.SEED).shuffle(names)
    def ready(name):
        return (root / "respostas" / f"{name}.json").exists()

    def invoke(client, name):
        body = plan["requests"][name]
        request_sha256 = wire_digest(body)
        path = root / "respostas" / f"{name}.json"
        if path.exists():
            assert exp.load(path)["request_sha256"] == request_sha256
            return
        assert name.endswith(request_sha256)
        assert body["model"] == "gpt-5.4-mini" and body["reasoning_effort"] == "medium"
        assert body["max_completion_tokens"] == pilot.OUTPUT_LIMIT
        pending = root / "pendentes" / f"{name}.json"
        if pending.exists():
            raise RuntimeError(f"Tentativa anterior sem resposta consolidada: {name}")
        diag.save(pending, dict(request_sha256=request_sha256))
        response = None
        for attempt in range(5):
            response = client.post(HTTP, json=body)
            if response.status_code != 429:
                break
            time.sleep(min(20, max(2 ** attempt, float(response.headers.get("retry-after", "0")))))
        if response.status_code != 200:
            diag.save(root / "falhas-http" / f"{name}.json",
                      dict(status=response.status_code, response=response.text))
            if response.status_code == 429:
                pending.unlink()
            raise RuntimeError(f"HTTP {response.status_code} para {name}")
        payload = response.json()
        assert payload["model"] == SNAPSHOT and payload.get("usage"), name
        diag.save(path, dict(request_sha256=request_sha256, response=payload))
        pending.unlink()
        assert payload["choices"][0]["finish_reason"] == "stop", name

    failures = []
    with (exclusive_lock(root / "execucao.lock"),
          httpx.Client(headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
                       trust_env=False, timeout=120) as client,
          ThreadPoolExecutor(max_workers=workers) as pool):
        queue = [name for name in names if not ready(name)]
        for n, task in enumerate(as_completed({pool.submit(invoke, client, name): name for name in queue}), 1):
            try:
                task.result()
            except Exception as exc:
                failures.append(str(exc))
                print(method, "falha:", repr(exc), flush=True)
            if n % 100 == 0 or n == len(queue):
                print(method, "progresso", len(names) - len(queue) + n, "/", len(names), flush=True)
    assert all(ready(name) for name in names) and not failures, (method, failures)


def summary():
    baseline_data = exp.load(baseline.REPORT)
    gold = {r["id"]: r for r in baseline_data["cases"]}
    by_method = {}
    calls = {}
    request_plans = {}
    frozen_baseline = exp.load(baseline.WORK / "recuperacao.json")
    baseline_k15_changes = Counter()
    for method in METHODS:
        root = WORK / method
        plan = exp.load(root / "plano.json")
        request_plans[method] = dict(sha256=exp.digest(root / "plano.json"), execution=plan["manifest"])
        assert plan["cases"].keys() == gold.keys()
        parsed = {}
        usage = Counter()
        for name, proof in plan["references"].items():
            path = exp.ROOT / proof["response"]
            assert exp.digest(path) == proof["sha256"]
            parsed[name] = exp.load(path)
        for name, body in plan["requests"].items():
            item = exp.load(root / "respostas" / f"{name}.json")
            assert wire_digest(body) == item["request_sha256"] and name.endswith(item["request_sha256"])
            payload = item["response"]
            parsed[name] = payload
            for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
                usage[k] += payload["usage"][k]
            usage["cached_tokens"] += (payload["usage"].get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        rates = diag.DIAGNOSTIC_MODELS[MODEL][2]
        usage["usd_estimate"] = round((usage["prompt_tokens"] - usage["cached_tokens"]) * rates[0]
                                     + usage["cached_tokens"] * rates[1]
                                     + usage["completion_tokens"] * rates[2], 6)
        calls[method] = dict(new_calls=len(plan["requests"]), reused_k15_wires=len(plan["references"]), **usage)
        outcomes = {}
        for key, arms in plan["cases"].items():
            accepted = set(gold[key]["gold_codes"])
            if method == "baseline":
                old = [str(r["code"]) for r in frozen_baseline["cases"][key]["candidates"]]
                new = arms["15"]["pool"]
                baseline_k15_changes["same_order" if old == new else
                                     "reordered" if set(old) == set(new) else "different_set"] += 1
            outcomes[key] = {}
            for k, row in arms.items():
                pool = row["pool"]
                code = None
                if row["wire"]:
                    name = f'{key}--{row["wire"]}'
                    payload = parsed[name]
                    choice, = payload["choices"]
                    assert payload["model"] == SNAPSHOT and choice["finish_reason"] == "stop"
                    data = json.loads(choice["message"]["content"])
                    assert len(data["candidates"]) <= 1
                    if data["candidates"]:
                        code = str(data["candidates"][0]["code"]).strip()
                        if method == "baseline" and code not in pool:
                            code = None
                    assert code is None or code in pool, (method, key, k, code)
                outcomes[key][k] = dict(
                    pool=pool, pool_hit=bool(accepted & set(pool)), code=code,
                    outcome="empty" if code is None else "correct" if code in accepted else "incorrect",
                    reused_k15=bool(row["wire"] and name in plan["references"]),
                    selector_request_sha256=row["wire"],
                )
        by_method[method] = outcomes

    cases = {}
    groups = defaultdict(Counter)
    for key, row in gold.items():
        arms = {"15": {"baseline": by_method["baseline"][key]["15"],
                       "chain_kg": dict(pool_hit=row["chain_pool_hit"], outcome=row["chain_outcome"])}}
        for k in LIMITS:
            arms[str(k)] = {method: by_method[method][key][str(k)] for method in METHODS}
        cases[key] = dict(project=row["project"], origin=row["origin"], gold_codes=row["gold_codes"], arms=arms)
        for k, arms_for_k in arms.items():
            baseline_arm, chain_arm = (arms_for_k[m] for m in METHODS)
            before, after = (arm["outcome"] == "correct" for arm in (baseline_arm, chain_arm))
            for cohort in ("total", row["origin"], f"obra/{row['project']}"):
                groups[f"k{k}/{cohort}"].update(
                    n=1, baseline_correct=int(before), chain_correct=int(after),
                    baseline_only=int(before and not after), chain_only=int(after and not before),
                    baseline_pool_hit=int(baseline_arm["pool_hit"]), chain_pool_hit=int(chain_arm["pool_hit"]),
                    baseline_empty=int(baseline_arm["outcome"] == "empty"),
                    chain_empty=int(chain_arm["outcome"] == "empty"),
                )
                for method, current in (("baseline", before), ("chain", after)):
                    arm = "baseline" if method == "baseline" else "chain_kg"
                    reference = arms["15"][arm]["outcome"] == "correct"
                    groups[f"k{k}/{cohort}"].update({
                        f"{method}_gains_vs_k15": int(current and not reference),
                        f"{method}_losses_vs_k15": int(reference and not current),
                    })
    assert len(cases) == 754 and all(groups[f"k{k}/total"]["n"] == 754 for k in (15, *LIMITS))
    diagnostic = exp.load(WORK / "baseline-k15-repeticoes.json")
    diag.save(REPORT, dict(
        model_snapshot=SNAPSHOT, reasoning_effort="medium", k_values=sorted((*LIMITS, 15)),
        output_limit=pilot.OUTPUT_LIMIT, final_codes_per_service=1, classes=exp.CLASSES,
        chain_frozen_prefix=True, baseline_native_retrieval_per_k=True, historical_baseline_k15_correct=554,
        baseline_k15_changes=baseline_k15_changes, baseline_k15_local_repeat_diagnostic=diagnostic,
        k15_source_sha256=exp.digest(baseline.REPORT), calls=calls,
        plans=request_plans, groups=groups, cases=cases,
    ))
    for k in sorted((*LIMITS, 15)):
        print(k, dict(groups[f"k{k}/total"]))
    print(calls)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("phase", choices=("prepare", "run", "summary"))
    cli.add_argument("--method", choices=METHODS)
    cli.add_argument("--workers", type=int, default=16)
    args = cli.parse_args()
    if args.phase == "summary":
        summary()
    elif not args.method:
        cli.error("Informe --method.")
    elif args.phase == "run":
        execute(args.method, args.workers)
    elif args.method == "chain_kg":
        prepare_chain()
    else:
        prepare_baseline(args.workers)
