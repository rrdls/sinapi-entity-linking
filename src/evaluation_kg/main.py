#!/usr/bin/env python3
"""
CLI for evaluating SINAPI pipeline experiments.

Usage:
    python -m src.evaluation.main src/sinapi_agent/results/gpt-5-mini-20260214_222829
    python -m src.evaluation.main path/to/chain/results path/to/agent/results
    python -m src.evaluation.main path/to/results --json report.json
"""

from __future__ import annotations

import argparse
import json
import sys

from .evaluator import evaluate_experiment, print_report


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate SINAPI pipeline experiment results.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m src.evaluation.main src/chain/results/gpt-5-mini-20260214_213953
  python -m src.evaluation.main path/to/agent/results path/to/chain/results
  python -m src.evaluation.main path/to/results --json report.json
        """,
    )
    parser.add_argument(
        "results_dirs",
        nargs="+",
        help="Path(s) to experiment results directory",
    )
    parser.add_argument(
        "--json",
        nargs="?",
        const="report.json",
        default="report.json",
        metavar="FILE",
        help="Save detailed evaluation as JSON (default: report.json). Use --no-json to skip.",
    )
    parser.add_argument(
        "--no-json",
        action="store_true",
        help="Do not save JSON report",
    )

    args = parser.parse_args()

    all_evaluations = []

    for results_dir in args.results_dirs:
        try:
            evaluation = evaluate_experiment(results_dir)
            print_report(evaluation)
            all_evaluations.append(evaluation)
            print()
        except FileNotFoundError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)

    if not args.no_json:
        output = all_evaluations if len(all_evaluations) > 1 else all_evaluations[0]
        # Single experiment: save inside the results dir
        # Multiple experiments: save in cwd
        if len(args.results_dirs) == 1 and args.json == "report.json":
            from pathlib import Path
            json_path = str(Path(args.results_dirs[0]) / args.json)
        else:
            json_path = args.json
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        print(f"Report saved to: {json_path}")


if __name__ == "__main__":
    main()
