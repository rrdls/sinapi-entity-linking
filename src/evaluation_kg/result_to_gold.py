#!/usr/bin/env python3
"""Convert one KG pipeline result JSON into a draft gold-standard entry."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _components_from_product(product: dict[str, Any]) -> list[str]:
    branches = product.get("component_branches") or []
    branch_components = list(
        dict.fromkeys(
            str(branch.get("normalized_component"))
            for branch in branches
            if branch.get("normalized_component")
        )
    )
    return branch_components


def _sinapi_class_from_product(product: dict[str, Any]) -> str:
    classification = product.get("sinapi_classification") or {}
    classes = classification.get("classes") or []
    for item in classes:
        if isinstance(item, dict) and item.get("codigo"):
            return str(item["codigo"])
    return ""


def _functional_group_from_product(product: dict[str, Any]) -> str:
    branches = product.get("component_branches") or []
    for branch in branches:
        if isinstance(branch, dict) and branch.get("grupo_funcional_id"):
            return str(branch["grupo_funcional_id"])

    classification = product.get("functional_group_classification") or {}
    group = classification.get("group")
    if isinstance(group, dict) and group.get("grupo_funcional_id"):
        return str(group["grupo_funcional_id"])

    candidates = product.get("candidates") or []
    for item in candidates:
        if isinstance(item, dict) and item.get("grupo_funcional_id"):
            return str(item["grupo_funcional_id"])

    return ""


def _disambiguation_from_product(
    product: dict[str, Any],
    *,
    code_source: str,
) -> tuple[dict[str, str], str | None]:
    if code_source == "none":
        return {}, None

    if code_source == "disambiguation":
        disambiguation = product.get("disambiguation") or {}
        candidates = disambiguation.get("candidates") or []
        if candidates:
            top = candidates[0]
            code = top.get("code")
            if code:
                return (
                    {
                        "code": str(code),
                        "description": str(top.get("description") or ""),
                    },
                    "pipeline_disambiguation_top1",
                )

    if code_source in {"disambiguation", "candidate"}:
        candidates = product.get("candidates") or []
        if candidates:
            top = candidates[0]
            code = top.get("codigo_sinapi")
            if code:
                return (
                    {
                        "code": str(code),
                        "description": str(top.get("descricao") or ""),
                    },
                    "kg_candidate_top1",
                )

    return {}, None


def _gold_item_from_product(
    product: dict[str, Any],
    *,
    include_review_fields: bool,
    code_source: str,
) -> dict[str, Any]:
    classification = product.get("classification") or {}
    gold_disambiguation, disambiguation_source = _disambiguation_from_product(
        product,
        code_source=code_source,
    )
    gold_item: dict[str, Any] = {
        "gold_classification": {
            "classe_sinapi": _sinapi_class_from_product(product),
            "grupo_funcional_id": _functional_group_from_product(product),
            "caderno": str(classification.get("caderno") or ""),
            "componente_normalizado": _components_from_product(product),
        },
        "gold_extraction": product.get("extracted_attributes") or {},
        "gold_disambiguation": gold_disambiguation,
    }

    if include_review_fields:
        gold_item["review"] = {
            "status": "needs_review",
            "product_id": product.get("product_id"),
            "product_text": product.get("product_text"),
            "source_excerpt": product.get("source_excerpt"),
            "component_branch_count": len(product.get("component_branches") or []),
            "candidate_count": len(product.get("candidates") or []),
            "disambiguation_source": disambiguation_source,
        }

    return gold_item


def convert_result_to_gold_entry(
    result: dict[str, Any],
    *,
    include_review_fields: bool = False,
    code_source: str = "disambiguation",
) -> dict[str, Any]:
    chunk_id = result.get("chunk_id")
    if not chunk_id:
        raise ValueError("Result JSON does not contain chunk_id.")

    entry: dict[str, Any] = {
        "chunk_id": chunk_id,
        "gold_items": [
            _gold_item_from_product(
                product,
                include_review_fields=include_review_fields,
                code_source=code_source,
            )
            for product in result.get("pipeline_result", [])
        ],
    }

    return entry


def _iter_result_files(paths: list[Path]) -> list[Path]:
    result_files: list[Path] = []
    for path in paths:
        if not path.exists():
            raise FileNotFoundError(f"Result path not found: {path}")
        if path.is_dir():
            result_files.extend(
                sorted(
                    child
                    for child in path.glob("*.json")
                    if child.name != "report.json"
                )
            )
            continue
        result_files.append(path)
    return result_files


def convert_result_files_to_gold_entries(
    paths: list[Path],
    *,
    include_review_fields: bool = False,
    code_source: str = "disambiguation",
) -> list[dict[str, Any]]:
    entries = []
    for result_file in _iter_result_files(paths):
        result = _load_json(result_file)
        entries.append(
            convert_result_to_gold_entry(
                result,
                include_review_fields=include_review_fields,
                code_source=code_source,
            )
        )
    entries.sort(key=lambda item: item.get("chunk_id", ""))
    return entries


def merge_gold_entry(
    existing_gold: list[dict[str, Any]],
    entry: dict[str, Any],
    *,
    allow_duplicate: bool = False,
) -> list[dict[str, Any]]:
    if allow_duplicate:
        return [*existing_gold, entry]

    chunk_id = entry["chunk_id"]
    merged = [item for item in existing_gold if item.get("chunk_id") != chunk_id]
    merged.append(entry)
    return merged


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert one chain_kg result JSON into a draft dataset_gold entry.",
    )
    parser.add_argument(
        "result_paths",
        nargs="+",
        type=Path,
        help="Path(s) to chain_kg result JSON file(s) or result directory/directories.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Where to write the generated JSON. Defaults to stdout, or --append-to when provided.",
    )
    parser.add_argument(
        "--append-to",
        type=Path,
        default=None,
        help="Existing dataset_gold.json to update with this chunk entry.",
    )
    parser.add_argument(
        "--allow-duplicate",
        action="store_true",
        help="When using --append-to, append instead of replacing the same chunk_id.",
    )
    parser.add_argument(
        "--replace-all",
        action="store_true",
        help=(
            "Write only converted entries, replacing the whole target dataset. "
            "Useful to rebuild dataset_gold.json from a full result directory."
        ),
    )
    parser.add_argument(
        "--code-source",
        choices=["disambiguation", "candidate", "none"],
        default="disambiguation",
        help=(
            "Source for gold_disambiguation. 'disambiguation' uses top1 LLM "
            "disambiguation and falls back to top KG candidate; 'candidate' uses "
            "top KG candidate; 'none' leaves gold_disambiguation empty."
        ),
    )
    parser.add_argument(
        "--include-review-fields",
        action="store_true",
        help="Add review metadata such as product_text and source_excerpt.",
    )

    args = parser.parse_args()

    entries = convert_result_files_to_gold_entries(
        args.result_paths,
        include_review_fields=args.include_review_fields,
        code_source=args.code_source,
    )

    if args.append_to:
        if args.replace_all:
            payload = entries
        else:
            existing = _load_json(args.append_to)
            if not isinstance(existing, list):
                raise ValueError("--append-to must point to a JSON array.")
            payload = existing
            for entry in entries:
                payload = merge_gold_entry(
                    payload,
                    entry,
                    allow_duplicate=args.allow_duplicate,
                )
        output_path = args.output or args.append_to
        _write_json(output_path, payload)
        print(f"Gold dataset written: {output_path} ({len(payload)} chunks)")
        return

    payload = entries
    if args.output:
        _write_json(args.output, payload)
        print(f"Gold draft written: {args.output} ({len(payload)} chunks)")
        return

    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
