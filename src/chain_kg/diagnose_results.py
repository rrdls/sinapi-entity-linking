"""Build a compact analysis report for chain_kg experiment results."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluation_kg.evaluator import (  # noqa: E402
    evaluate_experiment,
    evaluate_single,
    load_results,
)


DEFAULT_RESULTS_DIR = Path("src/chain_kg/results")

PROBLEM_ORDER = [
    "sinapi_class",
    "functional_group",
    "component",
    "extraction",
    "disambiguation",
]


def _project_group(result: dict[str, Any]) -> str:
    return str(result.get("project_name") or "unknown")


def _source_type_group(result: dict[str, Any]) -> str:
    return str(result.get("source_type") or "unknown")


def _source_name_group(result: dict[str, Any]) -> str:
    return str(result.get("source_name") or "unknown")


def _metric_f1(evaluation: dict[str, Any], section: str) -> float:
    return float((evaluation.get(section) or {}).get("f1") or 0.0)


def _problem_group(result: dict[str, Any], evaluation: dict[str, Any]) -> str | None:
    gold_count = int(evaluation.get("gold_count") or 0)
    pipeline_count = int(evaluation.get("pipeline_count") or 0)

    if gold_count > 0 and pipeline_count > 0 and _metric_f1(evaluation, "sinapi_class") < 1.0:
        return "sinapi_class"

    if gold_count > 0 and pipeline_count > 0 and _metric_f1(evaluation, "functional_group") < 1.0:
        return "functional_group"

    if gold_count > 0 and pipeline_count > 0 and _metric_f1(evaluation, "component") < 1.0:
        return "component"

    extraction = evaluation.get("extraction") or {}
    extraction_has_gold = int(extraction.get("tp") or 0) + int(extraction.get("fn") or 0) > 0
    if extraction_has_gold and float(extraction.get("f1") or 0.0) < 1.0:
        return "extraction"

    disambiguation = evaluation.get("disambiguation") or {}
    if int(disambiguation.get("total") or 0) > 0 and float(
        disambiguation.get("chunk_hit_at_1", disambiguation.get("chunk_hit_at_3")) or 0.0
    ) < 1.0:
        return "disambiguation"

    return None


def build_diagnostic_report(
    results_dir: str | Path,
    *,
    limit: int | None = None,
    evaluation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    results_dir = Path(results_dir)
    results = load_results(results_dir)
    evaluation = evaluation or evaluate_experiment(results_dir)
    eval_by_id = {
        item.get("query_id"): item
        for item in evaluation.get("per_query", [])
        if isinstance(item, dict)
    }

    groups: dict[str, list[str]] = {problem: [] for problem in PROBLEM_ORDER}
    by_project: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"problem_counts": Counter(), "by_source_type": defaultdict(
            lambda: {"problem_counts": Counter(), "by_source_name": defaultdict(Counter)}
        )}
    )
    no_issue_count = 0
    skipped_count = 0

    for result in results:
        chunk_id = result.get("chunk_id")
        single_eval = eval_by_id.get(chunk_id) or evaluate_single(result)
        if single_eval.get("status") != "success":
            skipped_count += 1
            continue

        problem = _problem_group(result, single_eval)
        if problem is None:
            no_issue_count += 1
            continue

        chunk_id_text = str(chunk_id)
        groups[problem].append(chunk_id_text)
        project = _project_group(result)
        source_type = _source_type_group(result)
        source_name = _source_name_group(result)
        by_project[project]["problem_counts"][problem] += 1
        source_type_group = by_project[project]["by_source_type"][source_type]
        source_type_group["problem_counts"][problem] += 1
        source_type_group["by_source_name"][source_name][problem] += 1

    problem_counts = {
        problem: len(chunk_ids)
        for problem, chunk_ids in groups.items()
        if chunk_ids
    }

    return {
        "results_dir": str(results_dir),
        "total_chunks": len(results),
        "problem_chunks": sum(problem_counts.values()),
        "no_issue_chunks": no_issue_count,
        "skipped_chunks": skipped_count,
        "summary": evaluation.get("summary"),
        "problem_counts": problem_counts,
        "by_project": {
            project: {
                "problem_counts": {
                    problem: counts.get(problem, 0)
                    for problem in PROBLEM_ORDER
                    if counts.get(problem, 0)
                },
                "by_source_type": {
                    source_type: {
                        "problem_counts": {
                            problem: source_type_group["problem_counts"].get(problem, 0)
                            for problem in PROBLEM_ORDER
                            if source_type_group["problem_counts"].get(problem, 0)
                        },
                        "by_source_name": {
                            source_name: {
                                "problem_counts": {
                                    problem: source_name_counts.get(problem, 0)
                                    for problem in PROBLEM_ORDER
                                    if source_name_counts.get(problem, 0)
                                }
                            }
                            for source_name, source_name_counts in sorted(
                                source_type_group["by_source_name"].items()
                            )
                        },
                    }
                    for source_type, source_type_group in sorted(
                        project_group["by_source_type"].items()
                    )
                },
            }
            for project, project_group in sorted(by_project.items())
            for counts in [project_group["problem_counts"]]
        },
        "groups": {
            "by_problem": {
                problem: sorted(chunk_ids)
                for problem, chunk_ids in groups.items()
                if chunk_ids
            }
        },
        "notes": {
            "schema": "analysis_report_v4",
            "limit_per_group": None,
            "group_items": "Each group contains only chunk_id strings.",
            "classification": (
                "Each chunk is assigned to the first failing stage in pipeline order: "
                + ", ".join(PROBLEM_ORDER)
                + ". No probable-cause heuristic is applied."
            ),
            "group_filters": "Use group_by=by_problem and group=<problem> in MCP tools.",
        },
    }


def _resolve_results_dir(value: str) -> Path:
    path = Path(value)
    if path.exists():
        return path
    candidate = DEFAULT_RESULTS_DIR / value
    if candidate.exists():
        return candidate
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Diagnose chain_kg experiment results")
    parser.add_argument(
        "results_dir",
        help="Experiment folder path or folder name under src/chain_kg/results",
    )
    parser.add_argument(
        "--output",
        help="Output JSON path. Defaults to analysis_report.json inside the results folder.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Deprecated; ignored. Groups always include all chunk_ids.",
    )
    args = parser.parse_args()

    results_dir = _resolve_results_dir(args.results_dir)
    report = build_diagnostic_report(results_dir, limit=args.limit)
    output = Path(args.output) if args.output else results_dir / "analysis_report.json"
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Diagnostic report saved to: {output}")
    print(json.dumps({"problem_counts": report["problem_counts"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
