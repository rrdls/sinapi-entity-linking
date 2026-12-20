"""Legacy helper to derive normalized component labels from old gold files.

The canonical gold format now uses only
``gold_classification.componente_normalizado``. Prefer
``migrate_gold_component_normalizado.py`` for current gold files.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any
import unicodedata


DEFAULT_NORMALIZATION_ROOT = Path("data/component_normalization")


def _norm_key(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_text = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return " ".join(ascii_text.strip().upper().split())


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    text = str(value).strip()
    return [text] if text else []


def _load_component_mapping(root: Path) -> dict[tuple[str, str, str], str]:
    mapping: dict[tuple[str, str, str], str] = {}
    files = sorted(
        path
        for path in root.rglob("*.json")
        if path.name not in {"manifest.json", "caderno_template.json"}
    )
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("status") != "reviewed":
            continue
        classe = str(data.get("classe_sinapi") or "").strip()
        caderno = str(data.get("caderno") or "").strip()
        for group in data.get("normalized_components") or []:
            normalized = str(group.get("normalized_component_label") or "").strip()
            if not normalized:
                continue
            for original in group.get("original_components") or []:
                label = str(original.get("component_label") or "").strip()
                if not label:
                    continue
                key = (_norm_key(classe), _norm_key(caderno), _norm_key(label))
                previous = mapping.get(key)
                if previous and previous != normalized:
                    raise ValueError(
                        "Conflicting normalized component mapping for "
                        f"{classe} / {caderno} / {label}: {previous} != {normalized}"
                    )
                mapping[key] = normalized
            normalized_key = (_norm_key(classe), _norm_key(caderno), _norm_key(normalized))
            mapping.setdefault(normalized_key, normalized)
    return mapping


def enrich_gold_file(
    path: Path,
    mapping: dict[tuple[str, str, str], str],
    *,
    check: bool,
    strict: bool,
) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    updated = 0
    unchanged = 0
    missing: list[dict[str, str]] = []

    for entry in data:
        chunk_id = str(entry.get("chunk_id") or "")
        for item_index, item in enumerate(entry.get("gold_items") or []):
            classification = item.get("gold_classification") or {}
            classe = str(classification.get("classe_sinapi") or "").strip()
            caderno = str(classification.get("caderno") or "").strip()
            originals = _as_list(classification.get("componente"))
            normalized_values: list[str] = []

            for original in originals:
                key = (_norm_key(classe), _norm_key(caderno), _norm_key(original))
                normalized = mapping.get(key)
                if normalized is None:
                    missing.append(
                        {
                            "chunk_id": chunk_id,
                            "item_index": str(item_index),
                            "classe_sinapi": classe,
                            "caderno": caderno,
                            "componente": original,
                        }
                    )
                    continue
                if normalized not in normalized_values:
                    normalized_values.append(normalized)

            if normalized_values:
                old_value = classification.get("componente_normalizado")
                if old_value != normalized_values:
                    classification["componente_normalizado"] = normalized_values
                    item["gold_classification"] = classification
                    updated += 1
                else:
                    unchanged += 1

    if missing and strict:
        preview = "\n".join(
            f"- {m['chunk_id']} [{m['item_index']}]: {m['classe_sinapi']} | "
            f"{m['caderno']} | {m['componente']}"
            for m in missing[:20]
        )
        raise ValueError(
            f"{path}: {len(missing)} component(s) without normalized mapping.\n{preview}"
        )

    if not check:
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    return {
        "path": str(path),
        "updated_items": updated,
        "unchanged_items": unchanged,
        "skipped_components_without_mapping": len(missing),
        "check": check,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Legacy helper: derive gold_classification.componente_normalizado "
            "from old gold_classification.componente fields."
        ),
    )
    parser.add_argument("gold", nargs="+", type=Path, help="Gold JSON file(s) to update.")
    parser.add_argument(
        "--normalization-root",
        type=Path,
        default=DEFAULT_NORMALIZATION_ROOT,
        help="Root directory containing reviewed component normalization JSON files.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate mappings without writing files.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail when a gold component has no reviewed normalized mapping.",
    )
    args = parser.parse_args()

    mapping = _load_component_mapping(args.normalization_root)
    if not mapping:
        raise SystemExit(f"No reviewed normalization mappings found in {args.normalization_root}")

    summaries = [
        enrich_gold_file(path, mapping, check=args.check, strict=args.strict)
        for path in args.gold
    ]
    print(json.dumps(summaries, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
