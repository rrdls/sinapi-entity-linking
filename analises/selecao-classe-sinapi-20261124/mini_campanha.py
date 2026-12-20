"""Avaliar a configuração original do Chain KG com mini medium nos 754 serviços."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import experimento as exp
import testar_pipeline as pilot
from chain_kg import stage_diagnostics as diag
from evaluation_kg.service_decisions import summarize_service_decisions
from shared_extraction.extractor import exclusive_lock

ROOT = exp.WORK / "campanha-mini-original"
PILOT = exp.WORK / "pipeline-pareada-mini"
REPORT = exp.HERE / "resultado-campanha-mini-original.json"
SHARDS = 2
SNAPSHOT = diag.DIAGNOSTIC_MODELS["gpt-5.4-mini-openai"][1]


def campaign():
    plan, old_cases, source = pilot.inputs()
    assert len(source) == 754 and len({r["project"] for r in source.values()}) == 30
    all_cases = {}
    for key, entry in source.items():
        chunk = entry["chunk"]
        text = chunk["text"].strip()
        assert exp.sha256(chunk["text"].encode()).hexdigest() == chunk["text_sha256"]
        assert len(entry["gold"]["gold_items"]) == 1
        assert entry["gold"]["gold_items"][0]["gold_disambiguation"]
        with exp.focused_service_input(text):
            pass
        all_cases[key] = dict(
            id=key, text=text, project=entry["project"], origin=chunk["input_origin"],
            text_sha256=chunk["text_sha256"], historic_provider=entry["historic_provider"],
        )
    assert Counter(x["historic_provider"] for x in all_cases.values()) == {"OpenAI": 717, "OpenRouter": 37}
    assert all(all_cases[key]["text"] == old_cases[key]["text"] for key in old_cases)
    remaining = sorted(set(all_cases) - set(old_cases))
    assert len(remaining) == 711
    return plan, old_cases, source, all_cases, remaining


def run(shard, workers):
    plan, _, source, cases, remaining = campaign()
    subset = {key: cases[key] for key in remaining[shard::SHARDS]}
    print(f"Mini, original, lote {shard}: {len(subset)} serviços", flush=True)
    pilot.select_model("mini")
    pilot.WORK = ROOT / f"lote-{shard}"
    pilot.execute(workers, prepared=(plan, subset, source), arms=("original",))


def recover(key):
    plan, _, source, cases, remaining = campaign()
    assert key in remaining
    shard = remaining.index(key) % SHARDS
    original = ROOT / f"lote-{shard}"
    folder = original / "casos" / "original" / key
    with exclusive_lock(original / "execucao.lock"):
        calls = exp.load(folder / "ledger.json")["calls"]
        assert len(calls) == 1 and calls[0]["state"] == "reserved_uncertain"
        assert not (folder / "http/0001-response.json").exists()
        assert not (folder / "resultado.json").exists()
        pilot.select_model("mini")
        pilot.WORK = ROOT / "recuperacoes" / key
        pilot.execute(1, prepared=(plan, {key: cases[key]}, source), arms=("original",))
        diag.save(pilot.WORK / "tentativa-inicial.json", dict(
            initial_shard=shard, initial_ledger_sha256=exp.digest(folder / "ledger.json"),
            initial_request_sha256=exp.digest(folder / "http/0001-request.json"),
            reserved_usd=calls[0]["reserved_usd"], provider_usage_known=False,
        ))


def verify_settings(folder, expected_settings, frozen_input):
    meta = exp.load(folder / "execucao.json")
    assert meta["settings"] == expected_settings
    assert meta["frozen_plan_sha256"] == frozen_input
    assert meta["output_limit"] == pilot.OUTPUT_LIMIT and meta["model"] == "gpt-5.4-mini"
    return meta


def summary():
    plan, old_cases, source, cases, remaining = campaign()
    prior_plan = exp.digest(exp.WORK / "planejamento.json")
    pilot.select_model("mini")
    settings = {**pilot.SETTINGS, "kg_path": str(exp.KG.relative_to(exp.ROOT))}
    manifests = [verify_settings(PILOT, settings, prior_plan)]
    locations = {key: PILOT for key in old_cases}
    for shard in range(SHARDS):
        folder = ROOT / f"lote-{shard}"
        meta = verify_settings(folder, settings, prior_plan)
        keys = remaining[shard::SHARDS]
        assert meta["requested"] == dict(arms=["original"], ids=keys)
        manifests.append(meta)
        locations.update(dict.fromkeys(keys, folder))
    assert locations.keys() == cases.keys()
    recoveries = {}
    for record in sorted((ROOT / "recuperacoes").glob("*/tentativa-inicial.json")):
        key = record.parent.name
        assert key in remaining
        original = locations[key] / "casos" / "original" / key
        info = exp.load(record)
        assert not (original / "resultado.json").exists()
        assert info["initial_ledger_sha256"] == exp.digest(original / "ledger.json")
        assert info["initial_request_sha256"] == exp.digest(original / "http/0001-request.json")
        meta = verify_settings(record.parent, settings, prior_plan)
        assert meta["requested"] == dict(arms=["original"], ids=[key])
        manifests.append(meta)
        recoveries[key] = info
        locations[key] = record.parent

    gold = {key: entry["gold"]["gold_items"] for key, entry in source.items()}
    rows = []
    by_id = {}
    for key, case in cases.items():
        folder = locations[key] / "casos" / "original" / key
        raw = folder / "resultado.json"
        row = exp.load(raw)
        assert row["status"] == "success", (key, row.get("error"))
        assert row["arm"] == "original" and row["chunk_id"] == key and row["gold_items"] == gold[key]
        assert all(row[name] == settings[name] for name in (
            "model_key", "allowed_sinapi_classes", "limit_candidates", "reasoning_effort",
            "component_top_k", "caderno_top_k", "functional_group_top_k", "disambiguation_top_k",
            "disambiguation_mode",
        ))
        trace_path = Path(row["trace"]["path"])
        trace = exp.load(trace_path)
        assert trace["status"] == "success"
        assert trace["steps"][0]["prompt"] == exp.prompt(plan, "original", case)
        ledger_path = folder / "ledger.json"
        ledger = exp.load(ledger_path)
        assert len(ledger["calls"]) == len(trace["steps"])
        for call, step in zip(ledger["calls"], trace["steps"], strict=True):
            assert call["state"] == "confirmed" and call["response_model"] == SNAPSHOT
            assert call["context"] == {"chunk_id": key, "arm": "original"}
            assert call["finish_reasons"] == ["stop"]
            wire = exp.load(folder / "http" / f'{call["index"]:04d}-request.json')
            assert wire["messages"] == [dict(role="user", content=step["prompt"])]
            assert wire["model"] == "gpt-5.4-mini" and wire["reasoning_effort"] == "medium"
            assert wire["max_completion_tokens"] == pilot.OUTPUT_LIMIT
        item, = row["pipeline_result"]
        accepted = {str(x["code"]) for x in gold[key][0]["gold_disambiguation"]}
        pool = [str(x["codigo_sinapi"]) for x in item.get("candidates", [])]
        assert len(pool) == len(set(pool)) <= settings["limit_candidates"]
        classes = [x["codigo"] for x in (item.get("sinapi_classification") or {}).get("classes", [])]
        expected_class = gold[key][0]["gold_classification"]["classe_sinapi"]
        usage = Counter()
        for call in ledger["calls"]:
            usage.update({k: call["usage"][k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")})
        by_id[key] = dict(
            id=key, project=case["project"], origin=case["origin"], historic_provider=case["historic_provider"],
            region=source[key]["region"], reused_pilot=key in old_cases,
            historical_nano=source[key]["historical"], gold_codes=sorted(accepted),
            expected_class=expected_class, selected_classes=classes, class_hit=expected_class in classes,
            pool=pool, pool_hit=bool(accepted.intersection(pool)), stopped_at=item.get("failure_stage"),
            raw_sha256=exp.digest(raw), trace_sha256=exp.digest(trace_path),
            ledger_sha256=exp.digest(ledger_path), calls=len(ledger["calls"]), tokens=dict(usage),
            usd_estimate=sum(c["estimated_usd"] for c in ledger["calls"]),
        )
        rows.append(row)
    native = summarize_service_decisions(rows, gold)
    assert native["summary"]["invalid_output"] == native["summary"]["execution_error"] == 0
    splits = defaultdict(list)
    for service in native["per_service"]:
        key = service["query_id"]
        row = by_id[key]
        row["outcome"] = service["outcome"]
        row["code"] = service["returned_code"]
        assert row["code"] is None or row["code"] in row["pool"]
        for field in ("project", "origin", "region", "historic_provider"):
            splits[f"{field}/{row[field]}"].append(row)
        splits["all"].append(row)
        splits["pilot_43" if row["reused_pilot"] else "expansion_711"].append(row)
    summary = {}
    for group, entries in sorted(splits.items()):
        states = Counter(row["outcome"] for row in entries)
        pair = Counter(f'{int(row["historical_nano"]["outcome"] == "correct")}'
                       f'{int(row["outcome"] == "correct")}' for row in entries)
        summary[group] = dict(
            n=len(entries), correct=states["correct"], incorrect=states["incorrect"], empty=states["empty"],
            class_hit=sum(r["class_hit"] for r in entries), pool_hit=sum(r["pool_hit"] for r in entries),
            historical_nano_pair=pair, calls=sum(r["calls"] for r in entries),
            tokens=sum(r["tokens"]["total_tokens"] for r in entries),
            usd_estimate=round(sum(r["usd_estimate"] for r in entries), 6),
        )
    project_accuracy = [
        value["correct"] / value["n"] for name, value in summary.items() if name.startswith("project/")
    ]
    assert len(project_accuracy) == 30
    config = dict(model_snapshot=SNAPSHOT, settings=settings, prompt_arm="original",
                  historical_comparison_descriptive=True, native_macro_project_accuracy=mean(project_accuracy),
                  chunks_sha256=exp.digest(exp.INPUT), manifests=manifests)
    diag.save(REPORT, dict(config=config, reused_pilot=43, new_services=711,
                          recovered_unconfirmed_attempts=recoveries,
                          native_summary=native["summary"], summary=summary, cases=list(by_id.values())))
    for group in ("all", "origin/memorial", "origin/quantitativos", "historic_provider/OpenAI",
                  "historic_provider/OpenRouter", "pilot_43", "expansion_711"):
        if group in summary:
            print(group, summary[group])


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("phase", choices=("run", "recover", "summary"))
    cli.add_argument("--shard", type=int, choices=range(SHARDS))
    cli.add_argument("--workers", type=int, default=16)
    cli.add_argument("--case")
    args = cli.parse_args()
    if args.phase == "run":
        if args.shard is None:
            cli.error("Informe --shard no modo run.")
        run(args.shard, args.workers)
    elif args.phase == "recover":
        if not args.case:
            cli.error("Informe --case no modo recover.")
        recover(args.case)
    else:
        summary()
