"""Enrich KG gold standards with deterministic SINAPI class codes."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


DEFAULT_TAXONOMY_DIR = Path("src/taxonomy_deprecated/composicao_v2_normalized")
DEFAULT_GOLD_GLOB = "data/*/gold/dataset_gold.json"


def _load_class_by_caderno(taxonomy_dir: Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for path in sorted(taxonomy_dir.glob("SINAPI-CT-*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        caderno = str(data.get("caderno") or path.stem).strip()
        classe = data.get("classe_sinapi") or {}
        if isinstance(classe, dict):
            code = str(classe.get("codigo") or "").strip()
        else:
            code = str(classe or "").strip()

        if not caderno or not code:
            continue
        previous = mapping.get(caderno)
        if previous and previous != code:
            raise ValueError(
                f"Conflito de Classe SINAPI para {caderno}: {previous} != {code}"
            )
        mapping[caderno] = code
    return mapping


def _iter_gold_items(payload: Any) -> list[dict[str, Any]]:
    entries = payload if isinstance(payload, list) else payload.values()
    items: list[dict[str, Any]] = []
    for entry in entries:
        if isinstance(entry, dict):
            items.extend(entry.get("gold_items") or [])
    return items


def enrich_file(path: Path, class_by_caderno: dict[str, str]) -> tuple[int, int]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    updated = 0
    missing = 0
    for item in _iter_gold_items(payload):
        classification = item.get("gold_classification") or {}
        caderno = str(classification.get("caderno") or "").strip()
        classe = class_by_caderno.get(caderno)
        if not classe:
            missing += 1
            continue
        changed = False
        if item.pop("gold_sinapi_classification", None) is not None:
            changed = True
        if classification.get("classe_sinapi") != classe:
            classification["classe_sinapi"] = classe
            item["gold_classification"] = classification
            changed = True
        if changed:
            updated += 1

    if updated:
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return updated, missing


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Add gold_classification.classe_sinapi to KG gold standards."
    )
    parser.add_argument("--taxonomy-dir", type=Path, default=DEFAULT_TAXONOMY_DIR)
    parser.add_argument("--gold-glob", default=DEFAULT_GOLD_GLOB)
    parser.add_argument(
        "--include-backups",
        action="store_true",
        help="Also update paths containing 'backup'.",
    )
    args = parser.parse_args()

    class_by_caderno = _load_class_by_caderno(args.taxonomy_dir)
    gold_paths = sorted(Path(".").glob(args.gold_glob))
    if not args.include_backups:
        gold_paths = [path for path in gold_paths if "backup" not in str(path).lower()]

    total_updated = 0
    total_missing = 0
    for path in gold_paths:
        updated, missing = enrich_file(path, class_by_caderno)
        total_updated += updated
        total_missing += missing
        print(f"{path}: updated={updated} missing_caderno={missing}")

    print(f"total_updated={total_updated} total_missing_caderno={total_missing}")


if __name__ == "__main__":
    main()
