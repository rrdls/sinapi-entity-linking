"""Migrate gold files to the canonical ``componente_normalizado`` field.

The migration is intentionally conservative:

- if ``componente_normalizado`` already exists, keep it as the source of truth;
- otherwise move ``componente`` into ``componente_normalizado``;
- remove ``componente`` from every gold classification.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    text = str(value).strip()
    return [text] if text else []


def migrate_gold_file(path: Path, *, dry_run: bool = False) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    changed = 0
    kept_existing_normalized = 0
    moved_from_component = 0
    missing = 0

    for entry in payload:
        for gold_item in entry.get("gold_items") or []:
            classification = gold_item.get("gold_classification")
            if not isinstance(classification, dict):
                continue

            normalized = _as_list(classification.get("componente_normalizado"))
            component = _as_list(classification.get("componente"))

            if normalized:
                canonical = normalized
                kept_existing_normalized += 1
            elif component:
                canonical = component
                moved_from_component += 1
            else:
                canonical = []
                missing += 1

            before = dict(classification)
            classification.pop("componente", None)
            if canonical:
                classification["componente_normalizado"] = canonical

            if classification != before:
                changed += 1

    if changed and not dry_run:
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    return {
        "path": str(path),
        "changed_items": changed,
        "kept_existing_normalized": kept_existing_normalized,
        "moved_from_component": moved_from_component,
        "missing_component_fields": missing,
        "dry_run": dry_run,
    }


def _default_gold_files() -> list[Path]:
    return sorted(Path("data").glob("*/gold/dataset_gold.json"))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Migrate dataset_gold.json files to gold_classification.componente_normalizado.",
    )
    parser.add_argument(
        "gold_files",
        nargs="*",
        type=Path,
        help="Gold files to migrate. Defaults to data/*/gold/dataset_gold.json.",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    paths = args.gold_files or _default_gold_files()
    summaries = [migrate_gold_file(path, dry_run=args.dry_run) for path in paths]
    print(json.dumps(summaries, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
