"""Sync gold_items from dataset_gold.json into existing chain_kg result files."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

SRC_ROOT = Path(__file__).resolve().parents[1]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from dataset.chunk_loader import load_gold_standards  # noqa: E402


REPORT_FILENAMES = {"report.json", "analysis_report.json"}


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _iter_result_files(results_dir: Path, *, chunk_id: str | None = None) -> list[Path]:
    if chunk_id:
        path = results_dir / f"{chunk_id}.json"
        if not path.exists():
            raise FileNotFoundError(f"Result file not found: {path}")
        return [path]

    return sorted(
        path
        for path in results_dir.glob("*.json")
        if path.name not in REPORT_FILENAMES
    )


def sync_result_gold(
    *,
    results_dir: Path,
    gold_path: Path,
    chunk_id: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    gold_map = load_gold_standards(gold_path)
    result_files = _iter_result_files(results_dir, chunk_id=chunk_id)

    summary = {
        "results_dir": str(results_dir),
        "gold_path": str(gold_path),
        "result_files": len(result_files),
        "updated": 0,
        "unchanged": 0,
        "missing_in_gold": 0,
        "dry_run": dry_run,
        "changes": [],
    }

    for result_file in result_files:
        result = _load_json(result_file)
        result_chunk_id = result.get("chunk_id")
        if not result_chunk_id:
            summary["missing_in_gold"] += 1
            continue

        gold_entry = gold_map.get(result_chunk_id)
        if gold_entry is None:
            summary["missing_in_gold"] += 1
            continue

        old_gold_items = result.get("gold_items")
        new_gold_items = gold_entry.get("gold_items")
        old_has_gold = result.get("has_gold")
        new_has_gold = bool(new_gold_items)

        if old_gold_items == new_gold_items and old_has_gold == new_has_gold:
            summary["unchanged"] += 1
            continue

        summary["updated"] += 1
        summary["changes"].append(
            {
                "chunk_id": result_chunk_id,
                "old_gold_count": len(old_gold_items or []),
                "new_gold_count": len(new_gold_items or []),
                "old_has_gold": old_has_gold,
                "new_has_gold": new_has_gold,
            }
        )

        if dry_run:
            continue

        result["gold_items"] = new_gold_items
        result["has_gold"] = new_has_gold
        _write_json(result_file, result)

    return summary


def regenerate_reports(results_dir: Path) -> dict[str, str]:
    from chain_kg.diagnose_results import build_diagnostic_report
    from evaluation_kg.evaluator import evaluate_experiment

    report = evaluate_experiment(results_dir)
    report_path = results_dir / "report.json"
    _write_json(report_path, report)

    analysis_report = build_diagnostic_report(results_dir, evaluation=report)
    analysis_path = results_dir / "analysis_report.json"
    _write_json(analysis_path, analysis_report)

    return {
        "report": str(report_path),
        "analysis_report": str(analysis_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync gold_items from dataset_gold.json into chain_kg result JSON files.",
    )
    parser.add_argument(
        "--results-dir",
        required=True,
        type=Path,
        help="Experiment results directory with per-chunk JSON files.",
    )
    parser.add_argument(
        "--gold",
        required=True,
        type=Path,
        help="Path to dataset_gold.json.",
    )
    parser.add_argument(
        "--chunk-id",
        default=None,
        help="Optional single chunk_id to update.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would change without writing files.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print full JSON summary.",
    )
    parser.add_argument(
        "--update-report",
        action="store_true",
        help="Regenerate report.json and analysis_report.json after syncing.",
    )
    args = parser.parse_args()

    summary = sync_result_gold(
        results_dir=args.results_dir,
        gold_path=args.gold,
        chunk_id=args.chunk_id,
        dry_run=args.dry_run,
    )
    if args.update_report:
        if args.dry_run:
            summary["report_update_skipped"] = "dry_run enabled"
        else:
            summary["updated_reports"] = regenerate_reports(args.results_dir)

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    print("Sync result gold")
    for key in ["result_files", "updated", "unchanged", "missing_in_gold", "dry_run"]:
        print(f"- {key}: {summary[key]}")
    for change in summary["changes"][:20]:
        print(
            "- {chunk_id}: gold_items {old_gold_count} -> {new_gold_count}, "
            "has_gold {old_has_gold} -> {new_has_gold}".format(**change)
        )
    if len(summary["changes"]) > 20:
        print(f"- ... {len(summary['changes']) - 20} more changes")
    if summary.get("updated_reports"):
        print(f"- report: {summary['updated_reports']['report']}")
        print(f"- analysis_report: {summary['updated_reports']['analysis_report']}")
    if summary.get("report_update_skipped"):
        print(f"- report_update_skipped: {summary['report_update_skipped']}")


if __name__ == "__main__":
    main()
