"""Normalize ``composicao_v2`` JSON files deterministically.

This module never mutates source JSONs. It writes normalized copies and a
report so the process can be rerun when new cadernos are generated.
"""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from typing import Any

from .rules import nested_component_replacements


DEFAULT_INPUT_DIR = Path("src/taxonomy_deprecated/composicao_v2")
DEFAULT_OUTPUT_DIR = Path("src/taxonomy_deprecated/composicao_v2_normalized")


def _node_compositions(node: dict[str, Any]) -> list[dict[str, Any]]:
    compositions = node.get("composicoes")
    if isinstance(compositions, list):
        return [item for item in compositions if isinstance(item, dict)]
    composition = node.get("composicao")
    if isinstance(composition, dict):
        return [composition]
    return []


def _walk_normalize(
    node: dict[str, Any],
    *,
    caderno: str,
    path: tuple[str, ...],
    component_seen: bool,
    replacements: dict[tuple[str, tuple[str, ...]], str],
    report: dict[str, Any],
) -> None:
    rotulo = str(node.get("rotulo") or "").strip()
    classe = node.get("classe_semantica")
    current_path = (*path, rotulo) if rotulo else path

    report["nodes"] += 1
    if "composicao" in node:
        report["leaves"] += 1
        if not any(comp.get("codigo_sinapi") for comp in _node_compositions(node)):
            report["leaves_without_codigo_sinapi"].append(
                {"caderno": caderno, "path": list(current_path)}
            )

    if classe == "COMPONENTE" and component_seen:
        replacement = replacements.get((caderno, current_path))
        if replacement:
            node["classe_semantica"] = replacement
            report["corrections"].append(
                {
                    "caderno": caderno,
                    "path": list(current_path),
                    "from": "COMPONENTE",
                    "to": replacement,
                }
            )
            classe = replacement
        else:
            report["nested_component_remaining"].append(
                {"caderno": caderno, "path": list(current_path)}
            )

    next_component_seen = component_seen or classe == "COMPONENTE"
    for child in node.get("filhos", []) or []:
        _walk_normalize(
            child,
            caderno=caderno,
            path=current_path,
            component_seen=next_component_seen,
            replacements=replacements,
            report=report,
        )


def normalize_file(input_path: Path, output_path: Path) -> dict[str, Any]:
    data = json.loads(input_path.read_text(encoding="utf-8"))
    normalized = copy.deepcopy(data)
    caderno = normalized.get("caderno") or input_path.stem
    report: dict[str, Any] = {
        "caderno": caderno,
        "source": str(input_path),
        "output": str(output_path),
        "nodes": 0,
        "leaves": 0,
        "corrections": [],
        "nested_component_remaining": [],
        "leaves_without_codigo_sinapi": [],
    }

    replacements = nested_component_replacements()
    for tree in normalized.get("arvores", []) or []:
        _walk_normalize(
            tree,
            caderno=caderno,
            path=(),
            component_seen=False,
            replacements=replacements,
            report=report,
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(normalized, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def normalize_directory(input_dir: Path, output_dir: Path) -> dict[str, Any]:
    reports = []
    for input_path in sorted(input_dir.glob("SINAPI-CT-*.json")):
        reports.append(normalize_file(input_path, output_dir / input_path.name))

    summary = {
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "cadernos_total": len(reports),
        "nodes_total": sum(r["nodes"] for r in reports),
        "leaves_total": sum(r["leaves"] for r in reports),
        "corrections_total": sum(len(r["corrections"]) for r in reports),
        "nested_component_remaining_total": sum(
            len(r["nested_component_remaining"]) for r in reports
        ),
        "leaves_without_codigo_sinapi_total": sum(
            len(r["leaves_without_codigo_sinapi"]) for r in reports
        ),
        "files": reports,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Normalize composicao_v2 JSON files")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    summary = normalize_directory(args.input_dir, args.output_dir)
    print(json.dumps({
        "cadernos_total": summary["cadernos_total"],
        "corrections_total": summary["corrections_total"],
        "nested_component_remaining_total": summary["nested_component_remaining_total"],
        "leaves_without_codigo_sinapi_total": summary["leaves_without_codigo_sinapi_total"],
        "report": str(args.output_dir / "report.json"),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
