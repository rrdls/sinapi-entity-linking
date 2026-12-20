"""Consolidate native metrics, gold sensitivity and independent OpenRouter receipts."""
import argparse
from collections import Counter
from executar import EXPERIMENTS, HERE, INPUT, MODEL, PROJECT, WORK, baseline, chain, read
from orcamento import AUTHORIZED_CAP, RESERVE
from evaluation_kg.benchmark_artifacts import atomic_json


def report_data():
    rows = read(INPUT)["rows"]
    origin = {row["chunk"]["chunk_id"]: row["chunk"]["input_origin"] for row in rows}
    unresolved = set(read(WORK / "manifest.json")["unresolved_gold"])
    result = {"planned_services": len(origin), "unresolved_gold": sorted(unresolved), "arms": {}}
    for arm, variants in EXPERIMENTS.items():
        runner = chain if arm == "chain-kg" else baseline
        result["arms"][arm] = {}
        for k, variant in variants.items():
            folder = runner.RESULTS_DIR / runner.get_experiment_folder(MODEL, variant, PROJECT)
            report = read(folder / "report.json")
            native = report["service_decisions"]
            decisions = {case["query_id"]: case["outcome"] for case in native["per_service"]}
            assert decisions.keys() == origin.keys()
            recall = {case["query_id"]: bool((case.get("candidate_recall") or {}).get("hits"))
                      for case in report["per_query"] if case["status"] == "success"}
            splits = dict(total=set(origin), gold_sem_pendencias=set(origin) - unresolved,
                          memorial={key for key in origin if origin[key] == "memorial"},
                          quantitativos={key for key in origin if origin[key] == "quantitativos"})
            summary = {}
            for label, ids in splits.items():
                counts = Counter(decisions[ident] for ident in ids)
                done = len(ids) - counts["missing_result"] - counts["execution_error"]
                summary[label] = {
                    "planned": len(ids), "executed_without_error": done, "decisions": dict(sorted(counts.items())),
                    "candidate_hits": sum(recall.get(ident, False) for ident in ids),
                    "top1_among_executed": round(counts["correct"] / done, 6) if done else None,
                }
            result["arms"][arm][k] = {
                "summary_by_origin_and_sensitivity": summary,
                "native_summary": report["summary"],
                "execution_errors": report["execution_errors"],
                "missing": report["missing_queries"],
                "successful": report["successful_queries"],
            }

    spending = Counter()
    calls = Counter()
    for path in sorted((WORK / "http").glob("*/*-receipt.json")):
        receipt = read(path)
        lane = "chain-kg" if path.parent.name.startswith("chain-kg-") else "baseline"
        spending[lane] += receipt["charged_usd"]
        calls[lane] += 1
    outstanding = sum(read(path)["bound"] for path in (WORK / "http").glob("*/*-reservation.json")
                      if not path.with_name(path.name.replace("-reservation", "-receipt")).exists())
    result["budget"] = {
        "usd_cap": AUTHORIZED_CAP, "usd_operational_cap": round(AUTHORIZED_CAP - RESERVE, 2), "requests_by_lane": dict(calls),
        "accounted_by_lane_usd": {lane: round(amount, 8) for lane, amount in spending.items()},
        "unconfirmed_reserves_usd": round(outstanding, 8),
        "accounted_total_usd": round(sum(spending.values()) + outstanding, 8),
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-pilot", action="store_true")
    parser.add_argument("--verify-complete", action="store_true")
    args = parser.parse_args()
    result = report_data()
    cells = [cell for arm in result["arms"].values() for cell in arm.values()]
    if args.verify_pilot:
        assert len(cells) == 20 and all(cell["successful"] >= 11 for cell in cells), "Piloto incompleto"
        stamp = WORK / "piloto-validado.json"
        manifest = read(WORK / "manifest.json")
        if stamp.exists():
            assert read(stamp)["manifest"] == manifest
        else:
            assert result["budget"]["accounted_total_usd"] <= 1
            atomic_json(stamp, {"manifest": manifest, "budget": result["budget"]})
        print("Piloto validado", read(stamp)["budget"], flush=True)
        return
    atomic_json(HERE / "resumo.json", result)
    if args.verify_complete:
        assert len(cells) == 20 and all(cell["successful"] == 754 and cell["missing"] == 0 and
                                        cell["execution_errors"] == 0 for cell in cells), "Campanha incompleta"
        assert result["budget"]["accounted_total_usd"] <= AUTHORIZED_CAP
        print("Campanha validada", result["budget"], flush=True)


if __name__ == "__main__":
    main()
