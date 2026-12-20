"""Compare truncated and full caderno scopes on the frozen 64 cases."""
import argparse
import json
from pathlib import Path
from collections import Counter
from copy import deepcopy
from unittest.mock import patch

import testar_etapas_isoladas as isolated

exp, wire, diag = isolated.exp, isolated.wire, isolated.diag
WORK = exp.WORK / "escopo-caderno-mini"
ARMS = ("truncado", "completo")


def prepare():
    source = exp.load(isolated.WORK / "manifesto.json")
    assert source["kg_sha256"] == exp.digest(exp.KG)
    cases = [c for c in source["cases"] if c["stage"] == "caderno"]
    assert len(cases) == 64 and sum(c["stratum"] == "erro" for c in cases) == 10
    store = exp.p.build_store(kg_backend="local", kg_path=exp.KG)
    originals = {split: exp.load(isolated.WORK / split / "plano.json")["requests"]
                 for split in ("desenvolvimento", "reserva")}
    requests = {}
    for case in cases:
        baseline = originals[case["split"]][case["original"]]
        compact = exp.p._format_caderno_entries_with_scopes(store, case["entries"])
        with patch.object(exp.p, "_compact_scope", lambda scope: " ".join((scope or "").split())):
            full = exp.p._format_caderno_entries_with_scopes(store, case["entries"])
        variant = deepcopy(baseline)
        message, = variant["messages"]
        assert message["content"].count(compact) == 1, case["id"]
        assert [x for x in compact.splitlines() if not x.startswith("  Escopo:")] == [
            x for x in full.splitlines() if not x.startswith("  Escopo:")]
        message["content"] = message["content"].replace(compact, full, 1)
        case["scope_changed"] = compact != full
        for arm, body in zip(ARMS, (baseline, variant), strict=True):
            name = f"{case['id']}--{arm}--{wire.wire_digest(body)}"
            case[arm] = name
            requests[name] = body
    for path, obj in ((WORK / "casos.json", cases),
                      (WORK / "isolado/plano.json", {"requests": requests})):
        if path.exists():
            assert exp.load(path) == obj, path
        else:
            diag.save(path, obj)


def final_run(arm):
    from contextlib import nullcontext

    pilot = wire.pilot
    pilot.select_model("mini")
    pilot.WORK = WORK / "pipeline" / arm
    plan = exp.load(exp.WORK / "planejamento.json")
    source = {r["chunk"]["chunk_id"]: r for r in exp.load(exp.INPUT)["rows"]}
    metadata = exp.load(WORK / "casos.json")
    cases = {r["id"]: dict(r, text=source[r["id"]]["chunk"]["text"].strip()) for r in metadata}
    scope = (patch.object(exp.p, "_compact_scope", lambda text: " ".join((text or "").split()))
             if arm == "completo" else nullcontext())
    with scope:
        pilot.execute(10, prepared=(plan, cases, source), arms=("original",))


def final_summary():
    report_path = exp.HERE / "resultado-escopo-caderno-mini.json"
    report = exp.load(report_path)
    ids = {r["id"]: r for r in report["cases"]}
    store = exp.p.build_store(kg_backend="local", kg_path=exp.KG)
    observations = {}
    source = {r["chunk"]["chunk_id"]: r for r in exp.load(exp.INPUT)["rows"] if r["chunk"]["chunk_id"] in ids}
    for arm in ARMS:
        files = {key: WORK / "pipeline" / arm / "casos/original" / key / "resultado.json" for key in ids}
        rows = [exp.load(path) for path in files.values()]
        assert all(r["status"] == "success" for r in rows)
        gold = {key: source[key]["gold"]["gold_items"] for key in ids}
        assert all(r["gold_items"] == gold[r["chunk_id"]] for r in rows)
        by_id = {r["chunk_id"]: r for r in rows}
        summary = wire.pilot.summarize_service_decisions(rows, gold)
        observations[arm] = {r["query_id"]: r for r in summary["per_service"]}
        assert observations[arm].keys() == ids.keys()
        for key, observation in observations[arm].items():
            ledger = exp.load(files[key].parent / "ledger.json")["calls"]
            assert all(c["state"] == "confirmed" and c["response_model"] == wire.SNAPSHOT
                       and c["finish_reasons"] == ["stop"] for c in ledger)
            row = by_id[key]
            trace_path = Path(row["trace"]["path"])
            trace = exp.load(trace_path)
            steps = [step for step in trace["steps"] if step["step"] == "caderno_classification_by_functional_group"]
            assert len(steps) <= 1
            observation["caderno_reached"] = bool(steps)
            if steps:
                prompt = steps[0]["prompt"]
                context = prompt.split("Cadernos técnicos disponíveis,", 1)[1].split("\nTexto do chunk:", 1)[0]
                for entry in context.split("\nEntrada ")[1:]:
                    _, identity, *lines = entry.splitlines()
                    caderno = json.loads(identity)["caderno"]
                    scope = store.get_caderno_scope(caderno)
                    expected = (exp.p._compact_scope(scope) if arm == "truncado"
                                else " ".join((scope or "").split()))
                    scopes = [line for line in lines if line.startswith("  Escopo: ")]
                    assert scopes == ([f"  Escopo: {expected}"] if expected else []), (arm, key, caderno)
            item, = row["pipeline_result"]
            selected = {(book["caderno"], book["grupo_funcional_id"])
                        for book in (item.get("caderno_classification") or {}).get("items", [])}
            expected = gold[key][0]["gold_classification"]
            observation["caderno_hit"] = (expected["caderno"], expected["grupo_funcional_id"]) in selected
            accepted = {str(c["code"]) for c in gold[key][0]["gold_disambiguation"]}
            observation["pool_hit"] = any(str(c["codigo_sinapi"]) in accepted
                                          for c in item.get("candidates", []))
            observation["result_sha256"] = exp.digest(files[key])
            observation["trace_sha256"] = exp.digest(trace_path)
            observation["calls"] = len(ledger)
            observation["estimated_usd"] = sum(c["estimated_usd"] for c in ledger)
    paired = {}
    for label in ("todos", "erro", "controle"):
        keys = [key for key, row in ids.items() if label in ("todos", row["stratum"])]
        pairs = [(observations["truncado"][key]["outcome"] == "correct",
                  observations["completo"][key]["outcome"] == "correct") for key in keys]
        paired[label] = dict(n=len(pairs), truncado=sum(a for a, _ in pairs),
                             completo=sum(b for _, b in pairs),
                             ganhos=sum(not a and b for a, b in pairs),
                             perdas=sum(a and not b for a, b in pairs))
    consistent_gain = (paired["todos"]["completo"] > paired["todos"]["truncado"]
                       and paired["controle"]["perdas"] == 0)
    report["pipeline"] = {
        "comparison": paired,
        "passes_gain_without_control_losses": consistent_gain,
        "outcomes": observations,
        "intermediate": {arm: {field: sum(r[field] for r in rows.values())
                               for field in ("caderno_reached", "caderno_hit", "pool_hit", "calls", "estimated_usd")}
                         for arm, rows in observations.items()},
    }
    diag.save(report_path, report)
    print(paired, flush=True)


def summarize():
    cases = exp.load(WORK / "casos.json")
    rows = []
    for case in cases:
        outputs = {}
        for arm in ARMS:
            path = WORK / "isolado/respostas" / f"{case[arm]}.json"
            response = exp.load(path)
            assert case[arm].endswith(response["request_sha256"])
            payload = response["response"]
            choice, = payload["choices"]
            assert payload["model"] == wire.SNAPSHOT and choice["finish_reason"] == "stop"
            result = exp.p.CadernoClassificationResult.model_validate_json(choice["message"]["content"])
            result = exp.p._filter_caderno_result_by_entries(result, allowed_entries=case["entries"])
            metrics = diag.score("caderno", case, result.model_dump())
            outputs[arm] = dict(metrics, selected=len(result.items), usage=payload["usage"],
                                request_sha256=response["request_sha256"], response_sha256=exp.digest(path))
        rows.append({key: case[key] for key in ("id", "project", "origin", "split", "stratum", "scope_changed")}
                    | {"expected": case["gold_classification"]["caderno"], "results": outputs})
    summaries = {}
    for label in ("todos", "erro", "controle", "escopo_igual"):
        cohort = [r for r in rows if label in ("todos", r["stratum"])
                  or (label == "escopo_igual" and not r["scope_changed"])]
        old, new = ([r["results"][arm] for r in cohort] for arm in ARMS)
        pairs = list(zip(old, new, strict=True))
        summaries[label] = dict(n=len(cohort), truncado=sum(r["hit"] for r in old),
                                completo=sum(r["hit"] for r in new),
                                ganhos=sum(not a["hit"] and b["hit"] for a, b in pairs),
                                perdas=sum(a["hit"] and not b["hit"] for a, b in pairs),
                                extras_truncado=sum(len(r["extra"]) for r in old),
                                extras_completo=sum(len(r["extra"]) for r in new),
                                selecionados_truncado=sum(r["selected"] for r in old),
                                selecionados_completo=sum(r["selected"] for r in new))
    token_usage = {arm: Counter() for arm in ARMS}
    for row in rows:
        for arm in ARMS:
            usage = row["results"][arm]["usage"]
            token_usage[arm].update(prompt=usage["prompt_tokens"], completion=usage["completion_tokens"],
                                    cached=(usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0))
    input_price, cached_price, output_price = diag.DIAGNOSTIC_MODELS[wire.MODEL][2]
    costs = {arm: round((usage["prompt"] - usage["cached"]) * input_price
                       + usage["cached"] * cached_price + usage["completion"] * output_price, 6)
             for arm, usage in token_usage.items()}
    report = dict(model=wire.SNAPSHOT, reasoning_effort="medium", comparison=summaries, cases=rows,
                  token_usage=token_usage, estimated_usd=costs,
                  reference_sha256=exp.digest(isolated.WORK / "manifesto.json"),
                  plan_sha256=exp.digest(WORK / "isolado/plano.json"), kg_sha256=exp.digest(exp.KG))
    diag.save(exp.HERE / "resultado-escopo-caderno-mini.json", report)
    print(summaries, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "execute", "summary", "final-truncado", "final-completo", "final-summary"))
    args = parser.parse_args()
    if args.action == "prepare":
        prepare()
    elif args.action == "execute":
        with patch.object(wire, "WORK", WORK):
            wire.execute("isolado", 10)
    elif args.action == "final-summary":
        final_summary()
    elif args.action.startswith("final-"):
        final_run(args.action.removeprefix("final-"))
    else:
        summarize()
