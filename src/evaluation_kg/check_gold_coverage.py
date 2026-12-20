#!/usr/bin/env python3
"""
Check whether all chunks from a JSONL dataset exist in a gold JSON file.

Usage:
    python -m src.evaluation_kg.check_gold_coverage \
      data/ubs-porte-1/chunks/ubs-porte-1-all.jsonl \
      data/ubs-porte-1/gold/dataset_gold.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dataset.chunk_loader import load_chunks, load_gold_standards


def _load_gold_entries(path: str | Path) -> list[dict]:
    """Load raw gold entries from disk."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Gold standards file not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError(f"Gold standards must be a JSON array, got {type(data).__name__}")

    return [item for item in data if isinstance(item, dict)]


def _gold_entry_stats(entries: list[dict]) -> tuple[list[str], Counter[str], int, int, Counter[str]]:
    """Return chunk ids, duplicate counts, non-empty gold count, item count, and caderno counts."""
    chunk_ids: list[str] = []
    counts: Counter[str] = Counter()
    caderno_counts: Counter[str] = Counter()
    entries_with_gold_items = 0
    gold_items_total = 0
    for item in entries:
        chunk_id = item.get("chunk_id")
        if not chunk_id:
            continue
        chunk_ids.append(chunk_id)
        counts[chunk_id] += 1
        gold_items = item.get("gold_items") or []
        if isinstance(gold_items, list):
            gold_items_total += len(gold_items)
            if gold_items:
                entries_with_gold_items += 1
            for gold_item in gold_items:
                if not isinstance(gold_item, dict):
                    continue
                classification = gold_item.get("gold_classification") or {}
                caderno = classification.get("caderno") if isinstance(classification, dict) else None
                caderno_counts[str(caderno or "<sem caderno>")] += 1

    return chunk_ids, counts, entries_with_gold_items, gold_items_total, caderno_counts


def _chunk_source_type(chunk: dict) -> str:
    source_type = str(chunk.get("source_type") or "").strip().lower()
    if source_type:
        return source_type
    source_name = str(chunk.get("source_name") or "").strip().lower()
    suffix = Path(source_name).suffix.lower().lstrip(".")
    return suffix or "<sem tipo>"


def check_gold_coverage(chunks_path: str | Path, gold_path: str | Path) -> dict:
    """Compare chunk ids from a JSONL file against a gold JSON file."""
    chunks = load_chunks(chunks_path)
    gold_map = load_gold_standards(gold_path)

    chunk_ids = [chunk["chunk_id"] for chunk in chunks]
    chunk_id_set = set(chunk_ids)
    source_type_by_chunk_id = {
        chunk["chunk_id"]: _chunk_source_type(chunk)
        for chunk in chunks
        if chunk.get("chunk_id")
    }
    gold_ids = set(gold_map.keys())

    raw_gold_entries = _load_gold_entries(gold_path)
    raw_gold_ids, raw_gold_counts, entries_with_gold_items, gold_items_total, caderno_counts = (
        _gold_entry_stats(raw_gold_entries)
    )
    missing = [chunk_id for chunk_id in chunk_ids if chunk_id not in gold_ids]
    extra = sorted(gold_ids - chunk_id_set)
    duplicates = [
        {"chunk_id": chunk_id, "count": count}
        for chunk_id, count in raw_gold_counts.items()
        if count > 1
    ]
    duplicates.sort(key=lambda item: item["chunk_id"])

    chunks_by_source_type: Counter[str] = Counter(
        source_type_by_chunk_id.get(chunk_id, "<sem tipo>")
        for chunk_id in chunk_ids
    )
    gold_entries_by_source_type: Counter[str] = Counter()
    gold_entries_with_items_by_source_type: Counter[str] = Counter()
    gold_items_by_source_type: Counter[str] = Counter()
    for entry in raw_gold_entries:
        chunk_id = entry.get("chunk_id")
        if not chunk_id:
            continue
        source_type = source_type_by_chunk_id.get(chunk_id, "<fora dos chunks>")
        gold_entries_by_source_type[source_type] += 1
        gold_items = entry.get("gold_items") or []
        if isinstance(gold_items, list) and gold_items:
            gold_entries_with_items_by_source_type[source_type] += 1
            gold_items_by_source_type[source_type] += len(gold_items)

    return {
        "chunks_total": len(chunk_ids),
        "gold_entries_total": len(raw_gold_ids),
        "gold_chunk_ids_total": len(gold_ids),
        "gold_entries_with_items_total": entries_with_gold_items,
        "gold_entries_empty_total": len(raw_gold_ids) - entries_with_gold_items,
        "gold_items_total": gold_items_total,
        "gold_items_by_caderno": [
            {"caderno": caderno, "count": count}
            for caderno, count in sorted(caderno_counts.items())
        ],
        "by_source_type": [
            {
                "source_type": source_type,
                "chunks_total": chunks_by_source_type.get(source_type, 0),
                "gold_entries_total": gold_entries_by_source_type.get(source_type, 0),
                "gold_entries_with_items_total": (
                    gold_entries_with_items_by_source_type.get(source_type, 0)
                ),
                "gold_entries_empty_total": (
                    gold_entries_by_source_type.get(source_type, 0)
                    - gold_entries_with_items_by_source_type.get(source_type, 0)
                ),
                "gold_items_total": gold_items_by_source_type.get(source_type, 0),
            }
            for source_type in sorted(
                set(chunks_by_source_type)
                | set(gold_entries_by_source_type)
                | set(gold_entries_with_items_by_source_type)
                | set(gold_items_by_source_type)
            )
        ],
        "missing_total": len(missing),
        "missing_chunk_ids": missing,
        "extra_total": len(extra),
        "extra_chunk_ids": extra,
        "duplicate_total": len(duplicates),
        "duplicate_chunk_ids": duplicates,
        "coverage": (len(chunk_ids) - len(missing)) / len(chunk_ids) if chunk_ids else 1.0,
        "complete": not missing and not extra and not duplicates,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Check whether every chunk from a JSONL file has a gold entry.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m src.evaluation_kg.check_gold_coverage \
    data/ubs-porte-1/chunks/ubs-porte-1-all.jsonl \
    data/ubs-porte-1/gold/dataset_gold.json

  python -m src.evaluation_kg.check_gold_coverage \
    data/ubs-porte-1/chunks/ubs-porte-1-all.jsonl \
    data/ubs-porte-1/gold/dataset_gold.json \
    --json report.json
        """,
    )
    parser.add_argument("chunks", help="Path to the chunks JSONL file")
    parser.add_argument("gold", help="Path to the dataset_gold.json file")
    parser.add_argument(
        "--json",
        nargs="?",
        const="gold_coverage_report.json",
        default=None,
        metavar="FILE",
        help="Save the coverage report as JSON",
    )

    args = parser.parse_args()

    try:
        report = check_gold_coverage(args.chunks, args.gold)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    print(f"Chunks total        : {report['chunks_total']}")
    print(f"Gold entries total  : {report['gold_entries_total']}")
    print(f"Gold chunk ids total: {report['gold_chunk_ids_total']}")
    print(f"Gold with items     : {report['gold_entries_with_items_total']}")
    print(f"Gold empty          : {report['gold_entries_empty_total']}")
    print(f"Gold items total    : {report['gold_items_total']}")
    print(f"Coverage            : {report['coverage'] * 100:.1f}%")
    print(f"Missing total        : {report['missing_total']}")
    print(f"Extra total          : {report['extra_total']}")
    print(f"Duplicate total      : {report['duplicate_total']}")

    if report["missing_chunk_ids"]:
        print("\nMissing chunk_ids:")
        for chunk_id in report["missing_chunk_ids"]:
            print(f"- {chunk_id}")

    if report["extra_chunk_ids"]:
        print("\nExtra chunk_ids in gold:")
        for chunk_id in report["extra_chunk_ids"]:
            print(f"- {chunk_id}")

    if report["duplicate_chunk_ids"]:
        print("\nDuplicate gold chunk_ids:")
        for item in report["duplicate_chunk_ids"]:
            print(f"- {item['chunk_id']} (count={item['count']})")

    if report["gold_items_by_caderno"]:
        print("\nGold items by caderno:")
        for item in report["gold_items_by_caderno"]:
            print(f"- {item['caderno']}: {item['count']}")

    if report["by_source_type"]:
        print("\nBy source type:")
        for item in report["by_source_type"]:
            print(
                f"- {item['source_type']}: "
                f"chunks={item['chunks_total']} | "
                f"gold_entries={item['gold_entries_total']} | "
                f"with_items={item['gold_entries_with_items_total']} | "
                f"empty={item['gold_entries_empty_total']} | "
                f"gold_items={item['gold_items_total']}"
            )

    if args.json is not None:
        json_path = Path(args.json)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        print(f"\nReport saved to: {json_path}")

    if not report["complete"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
