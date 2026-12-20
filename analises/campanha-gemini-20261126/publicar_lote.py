"""Export a verified compact result per service and the corresponding native metrics."""
import argparse
from collections import Counter

from executar import EXPERIMENTS, HERE, INPUT, MODEL, PROJECT, WORK, baseline, chain, read
from evaluation_kg.benchmark_artifacts import atomic_json, current_result
from evaluation_kg.evaluator import _final_code_quality, _pred_candidate_codes_ordered


def publish(start, end):
    index = read(INPUT)["rows"][start:end]
    payload = {
        row["chunk"]["chunk_id"]: {
            "id": row["chunk"]["chunk_id"], "project": row["project"], "region": row["region"],
            "origin": row["chunk"]["input_origin"], "arms": {},
        } for row in index
    }
    observed = Counter()
    for arm, variants in EXPERIMENTS.items():
        runner = chain if arm == "chain-kg" else baseline
        for k, variant in variants.items():
            folder = runner.RESULTS_DIR / runner.get_experiment_folder(MODEL, variant, PROJECT)
            manifest = read(folder / "manifest.json")
            for ident, entry in payload.items():
                path = runner.get_result_path(MODEL, ident, variant, PROJECT)
                result = current_result(path, ident, manifest["inputs"][ident])
                if result is None:
                    observed["missing"] += 1
                    continue
                status = result["status"]
                observed[status] += 1
                items = result["pipeline_result"]
                gold = result["gold_items"]
                quality = _final_code_quality(items, gold)
                expected = {str(g["code"]) for item in gold for g in item["gold_disambiguation"]}
                candidates = [_pred_candidate_codes_ordered(item) for item in items]
                entry["arms"].setdefault(arm, {})[k] = {
                    "status": status,
                    "candidates": candidates,
                    "any_gold_in_candidates": any(expected.intersection(codes) for codes in candidates),
                    "selected": quality["returned_codes"],
                    "correct": bool(quality["acceptable_count"]),
                    "unacceptable": quality["unacceptable_codes"],
                }
    assert sum(observed.values()) == len(index) * 20
    if sum(observed.values()) == observed["missing"]:
        raise ValueError("O lote ainda não contém resultados")
    destination = HERE / "lotes"
    destination.mkdir(exist_ok=True)
    atomic_json(destination / f"{start + 1:03d}-{end:03d}.json", {
        "rows": list(payload.values()), "count": dict(observed), "expected_outputs": len(index) * 20,
    })
    print(dict(observed), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("start", type=int)
    parser.add_argument("end", type=int)
    args = parser.parse_args()
    publish(args.start, args.end)
