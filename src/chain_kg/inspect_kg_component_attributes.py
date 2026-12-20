"""Inspect whether KG components have attribute combinations."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

SRC_ROOT = Path(__file__).resolve().parents[1]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from chain_kg.graphdb_store import DEFAULT_GRAPHDB_QUERY_ENDPOINT, GraphDBKGStore
from chain_kg.kg_store import DEFAULT_KG_PATH, KGStore


def _build_store(args: argparse.Namespace) -> GraphDBKGStore | KGStore:
    backend = args.kg_backend.lower()
    if backend == "graphdb":
        return GraphDBKGStore(args.graphdb_endpoint)
    if backend == "local":
        return KGStore(args.kg_path)
    raise ValueError(f"Backend inválido: {args.kg_backend}")


def inspect_components(store: GraphDBKGStore | KGStore) -> dict[str, Any]:
    cadernos = store.classification_entries()
    rows: list[dict[str, Any]] = []
    totals = {
        "cadernos": len(cadernos),
        "components": 0,
        "components_with_attributes": 0,
        "components_without_attributes": 0,
    }
    by_caderno: dict[str, dict[str, Any]] = {}

    for caderno, components in sorted(cadernos.items()):
        caderno_summary = {
            "components": len(components),
            "components_with_attributes": 0,
            "components_without_attributes": 0,
        }
        totals["components"] += len(components)
        for component in sorted(components):
            combinations = store.get_component_attribute_combinations(caderno, component)
            attribute_names = sorted(
                {attr for combination in combinations for attr in combination}
            )
            has_attributes = bool(attribute_names)
            if has_attributes:
                totals["components_with_attributes"] += 1
                caderno_summary["components_with_attributes"] += 1
            else:
                totals["components_without_attributes"] += 1
                caderno_summary["components_without_attributes"] += 1
            rows.append(
                {
                    "caderno": caderno,
                    "component": component,
                    "has_attributes": has_attributes,
                    "attribute_names": attribute_names,
                    "combination_count": len(combinations),
                    "combinations": combinations,
                }
            )
        by_caderno[caderno] = caderno_summary

    return {
        "summary": totals,
        "by_caderno": by_caderno,
        "components_without_attributes": [
            row for row in rows if not row["has_attributes"]
        ],
        "components_with_attributes": [
            row for row in rows if row["has_attributes"]
        ],
        "all_components": rows,
    }


def _print_text(report: dict[str, Any], *, only_missing: bool) -> None:
    summary = report["summary"]
    print("Resumo")
    for key, value in summary.items():
        print(f"- {key}: {value}")

    rows = (
        report["components_without_attributes"]
        if only_missing
        else report["all_components"]
    )
    print()
    print("Componentes")
    for row in rows:
        marker = "SEM_ATTR" if not row["has_attributes"] else "COM_ATTR"
        attrs = ", ".join(row["attribute_names"]) if row["attribute_names"] else "-"
        print(
            f"- {marker} | {row['caderno']} | {row['component']} | "
            f"combinações={row['combination_count']} | atributos={attrs}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Inspect KG components with and without attributes."
    )
    parser.add_argument(
        "--kg-backend",
        choices=["graphdb", "local"],
        default="graphdb",
        help="KG backend to inspect.",
    )
    parser.add_argument(
        "--graphdb-endpoint",
        default=DEFAULT_GRAPHDB_QUERY_ENDPOINT,
        help="GraphDB repository query endpoint.",
    )
    parser.add_argument(
        "--kg-path",
        default=str(DEFAULT_KG_PATH),
        help="Local Turtle KG path when --kg-backend=local.",
    )
    parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="Output format.",
    )
    parser.add_argument(
        "--only-missing",
        action="store_true",
        help="Print only components without attributes in text mode.",
    )
    parser.add_argument(
        "--output",
        help="Optional output path.",
    )
    args = parser.parse_args()

    report = inspect_components(_build_store(args))
    if args.format == "json":
        content = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    else:
        from io import StringIO
        import contextlib

        buffer = StringIO()
        with contextlib.redirect_stdout(buffer):
            _print_text(report, only_missing=args.only_missing)
        content = buffer.getvalue()

    if args.output:
        Path(args.output).write_text(content, encoding="utf-8")
    else:
        print(content, end="")


if __name__ == "__main__":
    main()
