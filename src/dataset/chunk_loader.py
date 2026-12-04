"""
Shared chunk loader for benchmark experiments.

Loads chunk data from JSONL files and gold standards from JSON files.
Used by both chain and sinapi_agent benchmark runners.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional


def load_chunks(jsonl_path: str | Path) -> list[dict]:
    """Load all chunks from a JSONL file.

    Each line is a JSON object with at least:
        chunk_id, source_path, source_name, source_type, text, page

    Returns:
        List of chunk dicts, in order.
    """
    jsonl_path = Path(jsonl_path)
    if not jsonl_path.exists():
        raise FileNotFoundError(f"Chunks file not found: {jsonl_path}")

    chunks = []
    with open(jsonl_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                chunks.append(json.loads(line))

    return chunks


def load_gold_standards(json_path: str | Path) -> dict[str, dict]:
    """Load gold standards indexed by chunk_id.

    Input JSON is a list of objects, each with a 'chunk_id' field.

    Returns:
        Dict mapping chunk_id -> gold item dict.
    """
    json_path = Path(json_path)
    if not json_path.exists():
        raise FileNotFoundError(f"Gold standards file not found: {json_path}")

    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError(f"Gold standards must be a JSON array, got {type(data).__name__}")

    gold_map: dict[str, dict] = {}
    for item in data:
        chunk_id = item.get("chunk_id")
        if not chunk_id:
            continue
        if chunk_id in gold_map:
            raise ValueError(f"Duplicate gold chunk: {chunk_id}")
        gold_map[chunk_id] = item

    return gold_map


def has_coded_gold(gold: dict | None) -> bool:
    """Return True when a gold entry has at least one acceptable SINAPI code."""
    if not gold:
        return False
    gold_items = gold.get("gold_items")
    if not isinstance(gold_items, list):
        return False
    for gold_item in gold_items:
        if not isinstance(gold_item, dict):
            continue
        options = gold_item.get("gold_disambiguation")
        if not isinstance(options, list):
            continue
        for option in options:
            if isinstance(option, dict) and str(option.get("code") or "").strip():
                return True
    return False


def build_chunk_index(chunks: list[dict]) -> dict[str, int]:
    """Build an index mapping chunk_id -> position in the chunks list.

    Returns:
        Dict mapping chunk_id -> list index.
    """
    return {chunk["chunk_id"]: i for i, chunk in enumerate(chunks)}


def get_neighbor_chunks(
    chunks: list[dict],
    index: int,
    *,
    before: int = 1,
    after: int = 1,
) -> dict[str, list[dict]]:
    """Get neighboring chunks around a given index.

    Args:
        chunks: Full list of chunks (ordered).
        index: Index of the current chunk.
        before: Number of chunks before to include (clamped to 0).
        after: Number of chunks after to include (clamped to end).

    Returns:
        {"before": [chunk_dicts...], "current": chunk_dict, "after": [chunk_dicts...]}
    """
    if index < 0 or index >= len(chunks):
        raise IndexError(f"Chunk index {index} out of range [0, {len(chunks) - 1}]")

    before = max(0, before)
    after = max(0, after)

    start = max(0, index - before)
    end = min(len(chunks), index + after + 1)

    return {
        "before": chunks[start:index],
        "current": chunks[index],
        "after": chunks[index + 1 : end],
    }


def format_context_prompt(
    neighbors: dict[str, list[dict]],
) -> str:
    """Format neighbor chunks into a prompt string with section markers.

    Used by the chain benchmark runner to build the static ±1 context prompt.

    Args:
        neighbors: Result from get_neighbor_chunks().

    Returns:
        Formatted string with [CONTEXTO ANTERIOR], [TRECHO PRINCIPAL],
        [CONTEXTO POSTERIOR] sections.
    """
    parts = []

    if neighbors["before"]:
        texts = [c["text"] for c in neighbors["before"]]
        parts.append("[CONTEXTO ANTERIOR]")
        parts.append("\n\n".join(texts))
        parts.append("")

    parts.append("[TRECHO PRINCIPAL]")
    parts.append(neighbors["current"]["text"])

    if neighbors["after"]:
        parts.append("")
        parts.append("[CONTEXTO POSTERIOR]")
        texts = [c["text"] for c in neighbors["after"]]
        parts.append("\n\n".join(texts))

    return "\n".join(parts)
