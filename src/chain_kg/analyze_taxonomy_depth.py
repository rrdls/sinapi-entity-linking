"""Group normalized SINAPI cadernos by maximum tree nesting depth."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


DEFAULT_INPUT_DIR = Path("src/taxonomy_deprecated/composicao_v2_normalized")


def node_depth(node: dict[str, Any]) -> int:
    """Return maximum depth for a node, counting the current node as level 1."""
    children = node.get("filhos") or []
    if not children:
        return 1
    return 1 + max(node_depth(child) for child in children if isinstance(child, dict))


def caderno_max_depth(path: Path) -> tuple[str, int]:
    data = json.loads(path.read_text(encoding="utf-8"))
    caderno = data.get("caderno") or path.stem
    trees = [tree for tree in data.get("arvores", []) or [] if isinstance(tree, dict)]
    if not trees:
        return str(caderno), 0
    return str(caderno), max(node_depth(tree) for tree in trees)


def group_by_depth(input_dir: Path) -> dict[int, list[str]]:
    grouped: dict[int, list[str]] = {}
    for path in sorted(input_dir.glob("SINAPI-CT-*.json")):
        if path.name == "report.json":
            continue
        caderno, depth = caderno_max_depth(path)
        grouped.setdefault(depth, []).append(caderno)
    return {depth: sorted(cadernos) for depth, cadernos in sorted(grouped.items())}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Group composicao_v2_normalized cadernos by maximum nesting depth.",
    )
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output", type=Path, help="Optional JSON output path.")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable JSON instead of text.",
    )
    args = parser.parse_args()

    grouped = group_by_depth(args.input_dir)
    payload = {
        "input_dir": str(args.input_dir),
        "groups": {
            str(depth): cadernos for depth, cadernos in grouped.items()
        },
        "summary": {
            str(depth): len(cadernos) for depth, cadernos in grouped.items()
        },
    }

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    for depth, cadernos in grouped.items():
        print(f"{depth} NÍVEIS ({len(cadernos)} cadernos):")
        for caderno in cadernos:
            print(f"  - {caderno}")


if __name__ == "__main__":
    main()
