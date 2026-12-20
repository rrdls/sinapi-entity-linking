"""Evaluation orchestrator for the KG chain output."""

from __future__ import annotations

from collections import Counter
import json
import math
from pathlib import Path
from typing import Any

from .benchmark_artifacts import add_planned_summary, report_inputs, trace_reference_valid
from .metrics import (
    _normalize,
    _normalize_attribute_value,
    disambiguation_hit,
)


# ---------------------------------------------------------------------------
# Loading results (auto-detect format)
# ---------------------------------------------------------------------------

REPORT_FILENAMES = {"report.json", "analysis_report.json", "manifest.json"}


def _is_semantic_baseline(result: dict) -> bool:
    return result.get("baseline") == "semantic_qdrant_llm"


def _manifest_is_semantic_baseline(manifest: dict | None) -> bool:
    settings = (manifest or {}).get("settings") or {}
    # Older native manifests have the retrieval configuration but no method label.
    return _is_semantic_baseline(settings) or {
        "collection_name", "qdrant_url", "dense_provider",
    }.issubset(settings)


def _result_manifest(results_dir: str | Path) -> dict | None:
    path = Path(results_dir) / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def load_results(results_dir: str | Path) -> list[dict]:
    """Load chunk result JSON files from an experiment directory."""
    results_dir = Path(results_dir)
    if not results_dir.exists():
        raise FileNotFoundError(f"Results directory not found: {results_dir}")

    manifest = _result_manifest(results_dir)
    if manifest is not None:
        return list(report_inputs(results_dir, manifest["inputs"]).values())

    results = []

    json_files = sorted(jf for jf in results_dir.glob("*.json") if jf.name not in REPORT_FILENAMES)
    for jf in json_files:
        with open(jf, "r", encoding="utf-8") as f:
            result = json.load(f)
        if trace_reference_valid(result):
            results.append(result)

    return results


# ---------------------------------------------------------------------------
# Evaluate a single result
# ---------------------------------------------------------------------------

def _extract_gold_items(result: dict) -> list[dict]:
    """Extract gold items from a result dict.

    Expects result["gold_items"] = [{gold_classification, gold_extraction, gold_disambiguation}, ...]
    Returns empty list if no gold items found.
    """
    return result.get("gold_items") or []


def _split_components(value: Any) -> list[str]:
    if not value:
        return [""]
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()] or [""]
    text = str(value)
    parts = [part.strip() for part in text.split("|")]
    return [part for part in parts if part] or [text]


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _gold_disambiguation_codes(gold_disambiguation: Any) -> list[str]:
    """Extract acceptable SINAPI codes from the canonical candidate-object gold format."""
    codes: list[str] = []
    if not isinstance(gold_disambiguation, list):
        return codes

    for option in gold_disambiguation:
        if not isinstance(option, dict):
            continue
        code = str(option.get("code") or "").strip()
        if code:
            codes.append(code)

    return list(dict.fromkeys(codes))


def _gold_component_options(gold_item: dict) -> set[str]:
    classification = gold_item.get("gold_classification") or {}
    component_value = classification.get("componente_normalizado")
    components = [
        _normalize(component)
        for component in _as_list(component_value)
        if _normalize(component)
    ]
    return set(components)


def _gold_sinapi_class_options(gold_item: dict) -> set[str]:
    classification = gold_item.get("gold_classification") or {}
    code = _normalize(classification.get("classe_sinapi"))
    return {code} if code else set()


def _gold_functional_group_options(gold_item: dict) -> set[str]:
    classification = gold_item.get("gold_classification") or {}
    group_id = _normalize(classification.get("grupo_funcional_id"))
    return {group_id} if group_id else set()


def _pred_sinapi_class_codes(pred_item: dict) -> list[str]:
    classification = pred_item.get("sinapi_classification") or {}
    classes = classification.get("classes") or []
    codes = [_normalize(item.get("codigo")) for item in classes if isinstance(item, dict)]
    return [code for code in codes if code]


def _pred_sinapi_class_top1(pred_item: dict) -> list[str]:
    codes = _pred_sinapi_class_codes(pred_item)
    return codes[:1]


def _pred_functional_group_ids(pred_item: dict) -> list[str]:
    classification = pred_item.get("functional_group_classification") or {}
    groups = classification.get("groups")
    if isinstance(groups, list):
        ids = [
            _normalize(group.get("grupo_funcional_id"))
            for group in groups
            if isinstance(group, dict)
        ]
        return [group_id for group_id in ids if group_id]
    group = classification.get("group")
    if not isinstance(group, dict):
        return []
    group_id = _normalize(group.get("grupo_funcional_id"))
    return [group_id] if group_id else []


def _pred_functional_group_ids_top1(pred_item: dict) -> list[str]:
    return _pred_functional_group_ids(pred_item)[:1]


def _gold_caderno_options(gold_item: dict) -> set[str]:
    classification = gold_item.get("gold_classification") or {}
    caderno = _normalize(classification.get("caderno"))
    return {caderno} if caderno else set()


def _pred_cadernos(pred_item: dict) -> list[str]:
    caderno_classification = pred_item.get("caderno_classification") or {}
    items = caderno_classification.get("items")
    if isinstance(items, list):
        cadernos = [
            _normalize(item.get("caderno"))
            for item in items
            if isinstance(item, dict)
        ]
        return [caderno for caderno in cadernos if caderno]
    classification = pred_item.get("classification") or {}
    caderno = _normalize(classification.get("caderno"))
    return [caderno] if caderno else []


def _pred_cadernos_top1(pred_item: dict) -> list[str]:
    return _pred_cadernos(pred_item)[:1]


def _pred_components(pred_item: dict) -> list[str]:
    branches = pred_item.get("component_branches") or []
    return [
        _normalize(branch.get("normalized_component"))
        for branch in branches
        if _normalize(branch.get("normalized_component"))
    ]


def _pred_components_top1(pred_item: dict) -> list[str]:
    branches = pred_item.get("component_branches") or []
    for branch in branches:
        component = _normalize(branch.get("normalized_component"))
        if component:
            return [component]
    return []


def _component_option_set_from_branch(branch: dict) -> set[str]:
    labels = {_normalize(branch.get("normalized_component"))}
    return {label for label in labels if label}


def _pred_component_option_sets(pred_item: dict) -> list[set[str]]:
    branches = pred_item.get("component_branches") or []
    option_sets = [
        option_set
        for branch in branches
        if isinstance(branch, dict)
        and (option_set := _component_option_set_from_branch(branch))
    ]
    if option_sets:
        return option_sets

    return []


def _pred_component_option_sets_top1(pred_item: dict) -> list[set[str]]:
    option_sets = _pred_component_option_sets(pred_item)
    return option_sets[:1]


def _single_label_metrics_with_gold_options(
    gold_items: list[dict],
    pipeline_result: list[dict],
    *,
    gold_options_fn,
    pred_labels_fn,
) -> dict:
    unmatched_pred = Counter()
    for pred_item in pipeline_result:
        unmatched_pred.update(pred_labels_fn(pred_item))

    tp = fn = 0
    matched_gold_options: list[dict[str, Any]] = []
    missed_gold_options: list[dict[str, Any]] = []

    for gold_item in gold_items:
        options = gold_options_fn(gold_item)
        if not options:
            continue
        match = next((option for option in sorted(options) if unmatched_pred[option] > 0), None)
        if match is None:
            fn += 1
            missed_gold_options.append({"options": sorted(options)})
            continue
        tp += 1
        matched_gold_options.append(
            {
                "matched": match,
                "options": sorted(options),
            }
        )
        unmatched_pred[match] -= 1

    fp = sum(unmatched_pred.values())
    result = _prf_from_counts(tp, fp, fn)
    result.update(
        {
            "gold_total": sum(1 for item in gold_items if gold_options_fn(item)),
            "pred_total": sum(len(pred_labels_fn(item)) for item in pipeline_result),
            "gold_options": [sorted(gold_options_fn(item)) for item in gold_items],
            "pred_counts": [
                {"label": label, "count": count}
                for label, count in sorted(unmatched_pred.items())
                if count > 0
            ],
            "matched_gold_options": matched_gold_options,
            "missed_gold_options": missed_gold_options,
        }
    )
    return result


def _single_prediction_option_metrics_with_gold_options(
    gold_items: list[dict],
    pipeline_result: list[dict],
    *,
    gold_options_fn,
    pred_option_sets_fn,
) -> dict:
    unmatched_pred = [
        option_set
        for pred_item in pipeline_result
        for option_set in pred_option_sets_fn(pred_item)
        if option_set
    ]

    tp = fn = 0
    matched_gold_options: list[dict[str, Any]] = []
    missed_gold_options: list[dict[str, Any]] = []

    for gold_item in gold_items:
        options = gold_options_fn(gold_item)
        if not options:
            continue
        match_idx = next(
            (
                index
                for index, pred_options in enumerate(unmatched_pred)
                if pred_options & options
            ),
            None,
        )
        if match_idx is None:
            fn += 1
            missed_gold_options.append({"options": sorted(options)})
            continue
        matched_pred_options = unmatched_pred.pop(match_idx)
        matched_label = next(
            label for label in sorted(matched_pred_options) if label in options
        )
        tp += 1
        matched_gold_options.append(
            {
                "matched": matched_label,
                "options": sorted(options),
                "pred_options": sorted(matched_pred_options),
            }
        )

    fp = len(unmatched_pred)
    result = _prf_from_counts(tp, fp, fn)
    result.update(
        {
            "gold_total": sum(1 for item in gold_items if gold_options_fn(item)),
            "pred_total": sum(
                len(pred_option_sets_fn(item)) for item in pipeline_result
            ),
            "gold_options": [sorted(gold_options_fn(item)) for item in gold_items],
            "pred_counts": [
                {"options": sorted(option_set), "count": 1}
                for option_set in unmatched_pred
            ],
            "matched_gold_options": matched_gold_options,
            "missed_gold_options": missed_gold_options,
        }
    )
    return result


def _hit_metrics_with_gold_options(
    gold_items: list[dict],
    pipeline_result: list[dict],
    *,
    gold_options_fn,
    pred_labels_fn,
) -> dict:
    pred_labels = {
        label
        for pred_item in pipeline_result
        for label in pred_labels_fn(pred_item)
        if label
    }

    hits = total = 0
    missed_gold_options: list[dict[str, Any]] = []
    matched_gold_options: list[dict[str, Any]] = []
    for gold_item in gold_items:
        options = gold_options_fn(gold_item)
        if not options:
            continue
        total += 1
        match = next((option for option in sorted(options) if option in pred_labels), None)
        if match is None:
            missed_gold_options.append({"options": sorted(options)})
            continue
        hits += 1
        matched_gold_options.append({"matched": match, "options": sorted(options)})

    return {
        "hit_rate": round(hits / total, 4) if total > 0 else 0.0,
        "hits": hits,
        "total": total,
        "pred_labels": sorted(pred_labels),
        "matched_gold_options": matched_gold_options,
        "missed_gold_options": missed_gold_options,
    }


def _hit_metrics_with_prediction_options(
    gold_items: list[dict],
    pipeline_result: list[dict],
    *,
    gold_options_fn,
    pred_option_sets_fn,
) -> dict:
    pred_option_sets = [
        option_set
        for pred_item in pipeline_result
        for option_set in pred_option_sets_fn(pred_item)
        if option_set
    ]

    hits = total = 0
    missed_gold_options: list[dict[str, Any]] = []
    matched_gold_options: list[dict[str, Any]] = []
    for gold_item in gold_items:
        options = gold_options_fn(gold_item)
        if not options:
            continue
        total += 1
        match = next(
            (pred_options for pred_options in pred_option_sets if pred_options & options),
            None,
        )
        if match is None:
            missed_gold_options.append({"options": sorted(options)})
            continue
        hits += 1
        matched_label = next(label for label in sorted(match) if label in options)
        matched_gold_options.append(
            {
                "matched": matched_label,
                "options": sorted(options),
                "pred_options": sorted(match),
            }
        )

    return {
        "hit_rate": round(hits / total, 4) if total > 0 else 0.0,
        "hits": hits,
        "total": total,
        "pred_labels": sorted(
            {label for option_set in pred_option_sets for label in option_set}
        ),
        "matched_gold_options": matched_gold_options,
        "missed_gold_options": missed_gold_options,
    }


def _prf_from_counts(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def _has_valid_kg_extraction(pred_item: dict) -> bool:
    return bool(
        pred_item.get("component_branches")
        or pred_item.get("candidates")
        or pred_item.get("disambiguation")
    )


def _pred_disambiguation_codes(pred_item: dict) -> set[str]:
    return set(_pred_disambiguation_codes_ordered(pred_item))


def _pred_disambiguation_codes_ordered(pred_item: dict) -> list[str]:
    codes: list[str] = []
    disambiguation = pred_item.get("disambiguation")
    if disambiguation:
        for candidate in disambiguation.get("candidates", []):
            code = str(candidate.get("code") or "").strip()
            if code and code not in codes:
                codes.append(code)
    if isinstance(pred_item.get("candidates"), list):
        pool = set(_pred_candidate_codes_ordered(pred_item))
        return [code for code in codes if code in pool]
    return codes


def _pred_candidate_codes_ordered(pred_item: dict) -> list[str]:
    codes: list[str] = []
    for candidate in pred_item.get("candidates", []) or []:
        if not isinstance(candidate, dict):
            continue
        code = str(
            candidate.get("code")
            or candidate.get("codigo_sinapi")
            or ""
        ).strip()
        if code and code not in codes:
            codes.append(code)
    return codes


def _result_disambiguation_top_k(result: dict) -> int:
    value = result.get("disambiguation_top_k")
    if value is None:
        metadata = result.get("pipeline_metadata") or {}
        value = metadata.get("disambiguation_top_k")
    try:
        top_k = int(value)
    except (TypeError, ValueError):
        top_k = 1
    return max(1, top_k)


def _result_candidate_top_k(result: dict) -> int:
    metadata = result.get("pipeline_metadata") or {}
    for key in ("top_k", "limit_candidates"):
        value = result.get(key)
        if value is None:
            value = metadata.get(key)
        try:
            top_k = int(value)
        except (TypeError, ValueError):
            continue
        if top_k > 0:
            return top_k

    candidate_counts = [
        len(pred_item.get("candidates") or [])
        for pred_item in result.get("pipeline_result") or []
        if isinstance(pred_item, dict)
    ]
    return max(candidate_counts) if candidate_counts else 0


def _pipeline_health(pipeline_result: list[dict], *, semantic_baseline: bool = False) -> dict:
    total = len(pipeline_result)
    with_candidates = sum(1 for item in pipeline_result if item.get("candidates"))
    with_disambiguation = sum(
        1 for item in pipeline_result if _pred_disambiguation_codes(item)
    )
    component_rate = {}
    component_count = {}
    if not semantic_baseline:
        component_resolved = sum(1 for item in pipeline_result if item.get("component_branches"))
        component_rate["component_resolution_rate"] = round(component_resolved / total, 4) if total else 0.0
        component_count["component_resolved"] = component_resolved
    return {
        "total_products": total,
        **component_rate,
        "candidate_retrieval_rate": round(with_candidates / total, 4) if total else 0.0,
        "disambiguation_answer_rate": round(with_disambiguation / total, 4) if total else 0.0,
        **component_count,
        "with_candidates": with_candidates,
        "with_disambiguation": with_disambiguation,
    }


def _disambiguation_answer_diagnostics(results: list[dict]) -> dict:
    """Count ways a successful chunk can fail to provide a final SINAPI code."""
    empty_pipeline_result_count = 0
    missing_disambiguation_count = 0
    empty_disambiguation_candidates_count = 0
    invalid_final_output_count = 0

    for result in results:
        if result.get("status") != "success":
            continue
        pipeline_result = result.get("pipeline_result") or []
        if not pipeline_result:
            empty_pipeline_result_count += 1
            continue
        for pred_item in pipeline_result:
            disambiguation = pred_item.get("disambiguation")
            if disambiguation is None:
                missing_disambiguation_count += 1
                continue
            candidates = (
                disambiguation.get("candidates")
                if isinstance(disambiguation, dict)
                else None
            )
            raw_codes = _final_quality_codes(candidates)
            if pred_item.get("invalid_disambiguation_codes") or (
                isinstance(pred_item.get("candidates"), list)
                and raw_codes.difference(_pred_candidate_codes_ordered(pred_item))
            ):
                invalid_final_output_count += 1
            elif not candidates:
                empty_disambiguation_candidates_count += 1

    total_no_answer_count = (
        empty_pipeline_result_count
        + missing_disambiguation_count
        + empty_disambiguation_candidates_count
    )
    return {
        "invalid_final_output_count": invalid_final_output_count,
        "no_answer_count": total_no_answer_count,
        "total_no_answer_count": total_no_answer_count,
        "empty_pipeline_result_count": empty_pipeline_result_count,
        "missing_disambiguation_count": missing_disambiguation_count,
        "empty_disambiguation_candidates_count": empty_disambiguation_candidates_count,
    }


def _final_quality_codes(candidates: Any) -> set[str]:
    """Normalize this metric's codes without changing historical helpers."""
    if not isinstance(candidates, list):
        return set()
    return {
        str(candidate["code"]).strip() for candidate in candidates
        if isinstance(candidate, dict) and candidate.get("code") is not None
        and str(candidate["code"]).strip()
    }


def _final_code_quality(pipeline_result: list[dict], gold_items: list[dict]) -> dict:
    """Code acceptance against the input-level gold union; not product alignment."""
    gold = {
        code for item in gold_items
        for code in _final_quality_codes(item.get("gold_disambiguation"))
    }
    returned = set()
    for item in pipeline_result:
        codes = _final_quality_codes((item.get("disambiguation") or {}).get("candidates"))
        if isinstance(item.get("candidates"), list):
            codes.intersection_update(_pred_candidate_codes_ordered(item))
        returned.update(codes)
    acceptable = returned & gold
    unacceptable = returned - gold
    return {
        "eligible": bool(gold),
        "returned_codes": sorted(returned),
        "acceptable_codes": sorted(acceptable),
        "unacceptable_codes": sorted(unacceptable),
        "returned_count": len(returned),
        "acceptable_count": len(acceptable),
        "unacceptable_count": len(unacceptable),
        "acceptance_ratio": (
            round(len(acceptable) / len(returned), 4) if gold and returned else None
        ),
    }


def _final_code_quality_summary(success_evals: list[dict]) -> dict:
    eligible = [q["final_code_quality"] for q in success_evals if q["final_code_quality"]["eligible"]]
    answered = [q for q in eligible if q["returned_count"]]
    returned = sum(q["returned_count"] for q in eligible)
    acceptable = sum(q["acceptable_count"] for q in eligible)
    return {
        "evaluated": len(eligible),
        "answered_count": len(answered),
        "empty_count": len(eligible) - len(answered),
        "returned_count": returned,
        "acceptable_count": acceptable,
        "unacceptable_count": sum(q["unacceptable_count"] for q in eligible),
        "micro_acceptance_ratio": round(acceptable / returned, 4) if returned else None,
        "macro_acceptance_ratio": (
            round(sum(q["acceptable_count"] / q["returned_count"] for q in answered) / len(answered), 4)
            if answered else None
        ),
    }


def _evaluate_extraction(pipeline_result: list[dict], gold_items: list[dict]) -> dict:
    # Collect all gold attributes and all predicted attributes as counters per key
    gold_attr_values: dict[str, Counter] = {}
    for g in gold_items:
        ge = g.get("gold_extraction")
        if ge and isinstance(ge, dict):
            for key, val in ge.items():
                norm_val = _normalize_attribute_value(val)
                if norm_val:
                    gold_attr_values.setdefault(key.lower(), Counter())[norm_val] += 1

    pred_attr_values: dict[str, Counter] = {}
    for pr in pipeline_result:
        pe = pr.get("extracted_attributes", {})
        if pe and isinstance(pe, dict):
            for key, val in pe.items():
                norm_val = _normalize_attribute_value(val)
                if norm_val:
                    pred_attr_values.setdefault(key.lower(), Counter())[norm_val] += 1

    all_attr_keys = set(gold_attr_values.keys()) | set(pred_attr_values.keys())
    ext_tp = ext_fp = ext_fn = 0
    per_attribute = {}
    for key in sorted(all_attr_keys):
        g_vals = gold_attr_values.get(key, Counter())
        p_vals = pred_attr_values.get(key, Counter())
        matched = g_vals & p_vals
        fp_vals = p_vals - g_vals
        fn_vals = g_vals - p_vals
        ext_tp += sum(matched.values())
        ext_fp += sum(fp_vals.values())
        ext_fn += sum(fn_vals.values())
        per_attribute[key] = {
            "gold_counts": [{"value": k, "count": v} for k, v in sorted(g_vals.items())],
            "pred_counts": [{"value": k, "count": v} for k, v in sorted(p_vals.items())],
            "matched_counts": [{"value": k, "count": v} for k, v in sorted(matched.items())],
        }

    ext_precision = ext_tp / (ext_tp + ext_fp) if (ext_tp + ext_fp) > 0 else 0.0
    ext_recall = ext_tp / (ext_tp + ext_fn) if (ext_tp + ext_fn) > 0 else 0.0
    ext_f1 = (2 * ext_precision * ext_recall / (ext_precision + ext_recall)
              if (ext_precision + ext_recall) > 0 else 0.0)

    return {
        "precision": round(ext_precision, 4),
        "recall": round(ext_recall, 4),
        "f1": round(ext_f1, 4),
        "tp": ext_tp, "fp": ext_fp, "fn": ext_fn,
        "per_attribute": per_attribute,
    }


def _extraction_top1(pipeline_result, gold_items, component_top1, selected_extraction, *, scoped):
    component_correct = component_top1["tp"] > 0 and component_top1["fp"] == component_top1["fn"] == 0
    if not scoped:
        branches = [(item.get("component_branches") or [None])[0] for item in pipeline_result]
        available = all(isinstance(branch, dict) and "extracted_attributes" in branch for branch in branches)
        attributes = _evaluate_extraction(branches, gold_items) if available else selected_extraction
        return {
            **attributes,
            "evaluated": component_top1["f1"] == 1.0,
            "attribute_basis": "top1_component" if available else "legacy_selected_branch",
        }

    branch = next(
        (branch for item in pipeline_result for branch in item.get("component_branches") or []
         if isinstance(branch, dict) and _component_option_set_from_branch(branch)),
        None,
    )
    if branch is None or not isinstance(branch.get("extracted_attributes"), dict):
        return {
            "evaluated": False,
            "component_top1_correct": component_correct,
            "attribute_basis": "legacy_selected_branch" if branch is not None else "unavailable",
        }

    attributes = _evaluate_extraction([branch], gold_items)
    return {
        **attributes,
        "evaluated": component_correct and bool(attributes["tp"] + attributes["fn"]),
        "component_top1_correct": component_correct,
        "attribute_basis": "top1_component",
    }


def _without_gold_reference(extraction):
    return {
        **extraction,
        "predictions_without_gold_reference": extraction["fp"],
        "fp": None,
        "precision": None,
        "recall": None,
        "f1": None,
    }


def _evaluate_chain_kg_stages(
    result: dict, pipeline_result: list[dict], gold_items: list[dict], disambiguation_top_k: int,
) -> dict:
    # -- Classification ------------------------------------------------------
    sinapi_class_result = _single_label_metrics_with_gold_options(
        gold_items,
        pipeline_result,
        gold_options_fn=_gold_sinapi_class_options,
        pred_labels_fn=_pred_sinapi_class_codes,
    )
    functional_group_result = _single_label_metrics_with_gold_options(
        gold_items,
        pipeline_result,
        gold_options_fn=_gold_functional_group_options,
        pred_labels_fn=_pred_functional_group_ids,
    )
    functional_group_top1_result = _single_label_metrics_with_gold_options(
        gold_items,
        pipeline_result,
        gold_options_fn=_gold_functional_group_options,
        pred_labels_fn=_pred_functional_group_ids_top1,
    )
    functional_group_hit_result = _hit_metrics_with_gold_options(
        gold_items,
        pipeline_result,
        gold_options_fn=_gold_functional_group_options,
        pred_labels_fn=_pred_functional_group_ids,
    )
    caderno_result = _single_label_metrics_with_gold_options(
        gold_items,
        pipeline_result,
        gold_options_fn=_gold_caderno_options,
        pred_labels_fn=_pred_cadernos,
    )
    caderno_top1_result = _single_label_metrics_with_gold_options(
        gold_items,
        pipeline_result,
        gold_options_fn=_gold_caderno_options,
        pred_labels_fn=_pred_cadernos_top1,
    )
    caderno_hit_result = _hit_metrics_with_gold_options(
        gold_items,
        pipeline_result,
        gold_options_fn=_gold_caderno_options,
        pred_labels_fn=_pred_cadernos,
    )

    # gold_classification.componente_normalizado is the only gold component
    # field evaluated here.
    component_result = _single_prediction_option_metrics_with_gold_options(
        gold_items,
        pipeline_result,
        gold_options_fn=_gold_component_options,
        pred_option_sets_fn=_pred_component_option_sets,
    )
    sinapi_class_top1_result = _single_label_metrics_with_gold_options(
        gold_items,
        pipeline_result,
        gold_options_fn=_gold_sinapi_class_options,
        pred_labels_fn=_pred_sinapi_class_top1,
    )
    sinapi_class_hit_result = _hit_metrics_with_gold_options(
        gold_items,
        pipeline_result,
        gold_options_fn=_gold_sinapi_class_options,
        pred_labels_fn=_pred_sinapi_class_codes,
    )
    component_top1_result = _single_prediction_option_metrics_with_gold_options(
        gold_items,
        pipeline_result,
        gold_options_fn=_gold_component_options,
        pred_option_sets_fn=_pred_component_option_sets_top1,
    )
    component_hit_result = _hit_metrics_with_prediction_options(
        gold_items,
        pipeline_result,
        gold_options_fn=_gold_component_options,
        pred_option_sets_fn=_pred_component_option_sets,
    )

    scoped_extraction = (
        not result.get("baseline") and disambiguation_top_k == 1
        and len(gold_items) <= 1 and len(pipeline_result) <= 1
    )
    ext_result = _evaluate_extraction(pipeline_result, gold_items)
    top1_extraction = _extraction_top1(
        pipeline_result, gold_items, component_top1_result, ext_result, scoped=scoped_extraction,
    )
    explicit_empty = bool(gold_items) and all(item.get("gold_extraction") == {} for item in gold_items)
    attribute_coverage = {}
    if scoped_extraction:
        coverage = "annotated" if ext_result["tp"] + ext_result["fn"] else (
            "explicit_empty" if explicit_empty else "unavailable"
        )
        attribute_coverage["gold_attribute_coverage"] = coverage
        ext_result["attribute_basis"] = "selected_branch"
        if coverage == "unavailable":
            ext_result = _without_gold_reference(ext_result)
            if top1_extraction["attribute_basis"] == "top1_component":
                top1_extraction = _without_gold_reference(top1_extraction)

    return {
        "sinapi_class": sinapi_class_result,
        "functional_group": functional_group_result,
        "functional_group_top1": functional_group_top1_result,
        "functional_group_hit": functional_group_hit_result,
        "sinapi_class_top1": sinapi_class_top1_result,
        "sinapi_class_hit": sinapi_class_hit_result,
        "caderno": caderno_result,
        "caderno_top1": caderno_top1_result,
        "caderno_hit": caderno_hit_result,
        "component": component_result,
        "component_top1": component_top1_result,
        "component_hit": component_hit_result,
        "explicit_empty_gold_attributes": explicit_empty,
        **attribute_coverage,
        "extraction": ext_result,
        "extraction_component_top1": top1_extraction,
    }


def evaluate_single(result: dict, *, semantic_baseline: bool = False) -> dict:
    """Apply chunk-level metrics for the stages the method executes."""
    query_id = result.get("query_id") or result.get("chunk_id", "unknown")
    status = result.get("status", "unknown")

    if status != "success":
        return {
            "query_id": query_id,
            "status": status,
            "error": result.get("error"),
        }

    pipeline_result = result.get("pipeline_result", [])
    gold_items = _extract_gold_items(result)

    semantic_baseline = semantic_baseline or _is_semantic_baseline(result)
    disambiguation_top_k = _result_disambiguation_top_k(result)

    # -- Gold codes (used by disambiguation) ---------------------------------
    all_gold_codes = set()
    for g in gold_items:
        for code in _gold_disambiguation_codes(g.get("gold_disambiguation")):
            all_gold_codes.add(code)

    # -- Disambiguation (Hit@K: any predicted code in acceptable gold set) -----
    pred_codes = set()
    pred_codes_top1 = set()
    for pr in pipeline_result:
        pred_codes.update(_pred_disambiguation_codes(pr))
        ordered_codes = _pred_disambiguation_codes_ordered(pr)
        if ordered_codes:
            pred_codes_top1.add(ordered_codes[0])

    # Check each gold item
    hits_at_k = 0
    hits_at_1 = 0
    total = 0
    for g in gold_items:
        gold_codes = _gold_disambiguation_codes(g.get("gold_disambiguation"))
        if gold_codes:
            total += 1
            if any(disambiguation_hit(gold_code, list(pred_codes)) for gold_code in gold_codes):
                hits_at_k += 1
            if any(disambiguation_hit(gold_code, list(pred_codes_top1)) for gold_code in gold_codes):
                hits_at_1 += 1

    dis_result = {
        "chunk_hit_at_k": round(hits_at_k / total, 4) if total > 0 else 0.0,
        "chunk_hit_at_1": round(hits_at_1 / total, 4) if total > 0 else 0.0,
        "k": disambiguation_top_k,
        "hits": hits_at_k,
        "hits_at_k": hits_at_k,
        "hits_at_1": hits_at_1,
        "total": total,
        "gold_codes": sorted(all_gold_codes),
        "pred_codes": sorted(pred_codes),
        "pred_codes_top1": sorted(pred_codes_top1),
    }

    # -- Candidate generation (Recall@k before final disambiguation) ---------
    candidate_top_k = _result_candidate_top_k(result)
    candidate_codes = set()
    candidate_codes_ordered: list[str] = []
    for pr in pipeline_result:
        item_codes = _pred_candidate_codes_ordered(pr)
        limited_item_codes = item_codes[:candidate_top_k] if candidate_top_k else item_codes
        for code in limited_item_codes:
            candidate_codes.add(code)
            if code not in candidate_codes_ordered:
                candidate_codes_ordered.append(code)

    candidate_hits_at_k = 0
    candidate_total = 0
    for g in gold_items:
        gold_codes = _gold_disambiguation_codes(g.get("gold_disambiguation"))
        if gold_codes:
            candidate_total += 1
            if any(disambiguation_hit(gold_code, list(candidate_codes)) for gold_code in gold_codes):
                candidate_hits_at_k += 1

    candidate_recall_result = {
        "candidate_recall_at_k": (
            round(candidate_hits_at_k / candidate_total, 4)
            if candidate_total > 0
            else 0.0
        ),
        "k": candidate_top_k,
        "hits": candidate_hits_at_k,
        "total": candidate_total,
        "gold_codes": sorted(all_gold_codes),
        "candidate_codes": candidate_codes_ordered,
    }
    stage_results = {} if semantic_baseline else _evaluate_chain_kg_stages(
        result, pipeline_result, gold_items, disambiguation_top_k,
    )
    health_result = _pipeline_health(pipeline_result, semantic_baseline=semantic_baseline)

    return {
        "query_id": query_id,
        "status": status,
        "final_code_quality": _final_code_quality(pipeline_result, gold_items),
        **stage_results,
        "candidate_recall": candidate_recall_result,
        "disambiguation": dis_result,
        "pipeline_health": health_result,
        "pipeline_count": len(pipeline_result),
        "gold_count": len(gold_items),
    }


# ---------------------------------------------------------------------------
# Token usage aggregation
# ---------------------------------------------------------------------------


def _compute_token_usage_stats(results: list[dict]) -> dict | None:
    """Aggregate token usage across all results with captured usage.

    Reads the ``token_usage`` dict stored per-result by the benchmark
    runners and computes total, mean, and standard deviation for each
    token metric (input, output, reasoning, total) as well as LLM call
    count.

    Returns None if no token data is found.
    """
    input_tokens: list[int] = []
    output_tokens: list[int] = []
    reasoning_tokens: list[int] = []
    total_tokens: list[int] = []
    call_counts: list[int] = []

    for r in results:
        tu = r.get("token_usage")
        if not tu:
            continue
        totals = tu.get("totals")
        if not totals:
            continue
        input_tokens.append(totals.get("input_tokens", 0) or 0)
        output_tokens.append(totals.get("output_tokens", 0) or 0)
        reasoning_tokens.append(totals.get("reasoning_tokens", 0) or 0)
        total_tokens.append(totals.get("total_tokens", 0) or 0)
        call_counts.append(tu.get("call_count", 0) or 0)

    if not total_tokens:
        return None

    def _mean(vals: list[int | float]) -> float:
        return sum(vals) / len(vals) if vals else 0.0

    def _std(vals: list[int | float]) -> float:
        if len(vals) < 2:
            return 0.0
        m = _mean(vals)
        return math.sqrt(sum((v - m) ** 2 for v in vals) / (len(vals) - 1))

    n = len(total_tokens)
    return {
        "queries_with_token_data": n,
        "input_tokens": {
            "total": sum(input_tokens),
            "mean": round(_mean(input_tokens), 2),
            "std": round(_std(input_tokens), 2),
        },
        "output_tokens": {
            "total": sum(output_tokens),
            "mean": round(_mean(output_tokens), 2),
            "std": round(_std(output_tokens), 2),
        },
        "reasoning_tokens": {
            "total": sum(reasoning_tokens),
            "mean": round(_mean(reasoning_tokens), 2),
            "std": round(_std(reasoning_tokens), 2),
        },
        "total_tokens": {
            "total": sum(total_tokens),
            "mean": round(_mean(total_tokens), 2),
            "std": round(_std(total_tokens), 2),
        },
        "llm_calls": {
            "total": sum(call_counts),
            "mean": round(_mean(call_counts), 2),
            "std": round(_std(call_counts), 2),
        },
    }


# ---------------------------------------------------------------------------
# Aggregate evaluation across an experiment
# ---------------------------------------------------------------------------

def _project_group(result: dict) -> str:
    return str(result.get("project_name") or "unknown")


def _source_type_group(result: dict) -> str:
    return str(result.get("input_origin") or result.get("source_type") or "unknown")


def _source_name_group(result: dict) -> str:
    return str(result.get("source_name") or "unknown")


def _origin_source_memberships(result: dict) -> list[dict[str, str]]:
    project_sources = result.get("project_sources") or []
    memberships: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    if isinstance(project_sources, list):
        for source in project_sources:
            if not isinstance(source, dict):
                continue
            project = str(source.get("project_name") or "").strip()
            if not project:
                continue
            source_type = str(source.get("source_type") or result.get("source_type") or "unknown")
            source_name = str(source.get("source_name") or result.get("source_name") or "unknown")
            key = (project, source_type, source_name)
            if key in seen:
                continue
            seen.add(key)
            memberships.append(
                {
                    "project_name": project,
                    "source_type": source_type,
                    "source_name": source_name,
                }
            )

    if memberships:
        return memberships

    return [
        {
            "project_name": _project_group(result),
            "source_type": _source_type_group(result),
            "source_name": _source_name_group(result),
        }
    ]


def _avg(values: list) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def _summarize_chain_kg_stages(success_evals: list[dict]) -> dict:
    # Aggregate classification P/R/F1.
    # Only count queries that have gold labels for each classification layer.
    sinapi_class_with_gold = [
        q for q in success_evals if q["sinapi_class"]["gold_total"] > 0
    ]
    functional_group_with_gold = [
        q for q in success_evals if q["functional_group"]["gold_total"] > 0
    ]
    functional_group_top1_with_gold = [
        q for q in success_evals if q["functional_group_top1"]["gold_total"] > 0
    ]
    functional_group_hit_with_gold = [
        q for q in success_evals if q["functional_group_hit"]["total"] > 0
    ]
    caderno_with_gold = [
        q for q in success_evals if q["caderno"]["gold_total"] > 0
    ]
    caderno_top1_with_gold = [
        q for q in success_evals if q["caderno_top1"]["gold_total"] > 0
    ]
    caderno_hit_with_gold = [
        q for q in success_evals if q["caderno_hit"]["total"] > 0
    ]
    component_with_gold = [q for q in success_evals if q["component"]["gold_total"] > 0]
    sinapi_class_top1_with_gold = [
        q for q in success_evals if q["sinapi_class_top1"]["gold_total"] > 0
    ]
    sinapi_class_hit_with_gold = [
        q for q in success_evals if q["sinapi_class_hit"]["total"] > 0
    ]
    component_top1_with_gold = [
        q for q in success_evals if q["component_top1"]["gold_total"] > 0
    ]
    component_hit_with_gold = [
        q for q in success_evals if q["component_hit"]["total"] > 0
    ]

    # Aggregate extraction P/R/F1
    ext_with_gold = [q for q in success_evals
                     if q["extraction"]["tp"] + q["extraction"]["fn"] > 0]
    scoped_evals = [q for q in success_evals if "gold_attribute_coverage" in q]
    ext_component_top1_with_gold = [
        q for q in (scoped_evals or success_evals)
        if q["extraction_component_top1"]["evaluated"]
        and q["extraction_component_top1"]["tp"] + q["extraction_component_top1"]["fn"] > 0
    ]

    summary = {
        "sinapi_class": {
            "avg_precision": _avg([
                q["sinapi_class"]["precision"] for q in sinapi_class_with_gold
            ]),
            "avg_recall": _avg([
                q["sinapi_class"]["recall"] for q in sinapi_class_with_gold
            ]),
            "avg_f1": _avg([q["sinapi_class"]["f1"] for q in sinapi_class_with_gold]),
            "evaluated": len(sinapi_class_with_gold),
        },
        "sinapi_class_top1": {
            "avg_precision": _avg([
                q["sinapi_class_top1"]["precision"] for q in sinapi_class_top1_with_gold
            ]),
            "avg_recall": _avg([
                q["sinapi_class_top1"]["recall"] for q in sinapi_class_top1_with_gold
            ]),
            "avg_f1": _avg([
                q["sinapi_class_top1"]["f1"] for q in sinapi_class_top1_with_gold
            ]),
            "evaluated": len(sinapi_class_top1_with_gold),
        },
        "sinapi_class_hit": {
            "avg_hit_rate": _avg([
                q["sinapi_class_hit"]["hit_rate"] for q in sinapi_class_hit_with_gold
            ]),
            "evaluated": len(sinapi_class_hit_with_gold),
        },
        "functional_group": {
            "avg_precision": _avg([
                q["functional_group"]["precision"] for q in functional_group_with_gold
            ]),
            "avg_recall": _avg([
                q["functional_group"]["recall"] for q in functional_group_with_gold
            ]),
            "avg_f1": _avg([
                q["functional_group"]["f1"] for q in functional_group_with_gold
            ]),
            "evaluated": len(functional_group_with_gold),
        },
        "functional_group_top1": {
            "avg_precision": _avg([
                q["functional_group_top1"]["precision"]
                for q in functional_group_top1_with_gold
            ]),
            "avg_recall": _avg([
                q["functional_group_top1"]["recall"]
                for q in functional_group_top1_with_gold
            ]),
            "avg_f1": _avg([
                q["functional_group_top1"]["f1"]
                for q in functional_group_top1_with_gold
            ]),
            "evaluated": len(functional_group_top1_with_gold),
        },
        "functional_group_hit": {
            "avg_hit_rate": _avg([
                q["functional_group_hit"]["hit_rate"]
                for q in functional_group_hit_with_gold
            ]),
            "evaluated": len(functional_group_hit_with_gold),
        },
        "caderno": {
            "avg_precision": _avg([q["caderno"]["precision"] for q in caderno_with_gold]),
            "avg_recall": _avg([q["caderno"]["recall"] for q in caderno_with_gold]),
            "avg_f1": _avg([q["caderno"]["f1"] for q in caderno_with_gold]),
            "evaluated": len(caderno_with_gold),
        },
        "caderno_top1": {
            "avg_precision": _avg([
                q["caderno_top1"]["precision"] for q in caderno_top1_with_gold
            ]),
            "avg_recall": _avg([
                q["caderno_top1"]["recall"] for q in caderno_top1_with_gold
            ]),
            "avg_f1": _avg([
                q["caderno_top1"]["f1"] for q in caderno_top1_with_gold
            ]),
            "evaluated": len(caderno_top1_with_gold),
        },
        "caderno_hit": {
            "avg_hit_rate": _avg([
                q["caderno_hit"]["hit_rate"] for q in caderno_hit_with_gold
            ]),
            "evaluated": len(caderno_hit_with_gold),
        },
        "component": {
            "avg_precision": _avg([q["component"]["precision"] for q in component_with_gold]),
            "avg_recall": _avg([q["component"]["recall"] for q in component_with_gold]),
            "avg_f1": _avg([q["component"]["f1"] for q in component_with_gold]),
            "evaluated": len(component_with_gold),
        },
        "component_top1": {
            "avg_precision": _avg([
                q["component_top1"]["precision"] for q in component_top1_with_gold
            ]),
            "avg_recall": _avg([
                q["component_top1"]["recall"] for q in component_top1_with_gold
            ]),
            "avg_f1": _avg([
                q["component_top1"]["f1"] for q in component_top1_with_gold
            ]),
            "evaluated": len(component_top1_with_gold),
        },
        "component_hit": {
            "avg_hit_rate": _avg([
                q["component_hit"]["hit_rate"] for q in component_hit_with_gold
            ]),
            "evaluated": len(component_hit_with_gold),
        },
        "extraction": {
            "avg_precision": _avg([q["extraction"]["precision"] for q in ext_with_gold]),
            "avg_recall": _avg([q["extraction"]["recall"] for q in ext_with_gold]),
            "avg_f1": _avg([q["extraction"]["f1"] for q in ext_with_gold]),
            "evaluated": len(ext_with_gold),
        },
        "extraction_component_top1": {
            "avg_precision": _avg([
                q["extraction_component_top1"]["precision"]
                for q in ext_component_top1_with_gold
            ]),
            "avg_recall": _avg([
                q["extraction_component_top1"]["recall"]
                for q in ext_component_top1_with_gold
            ]),
            "avg_f1": _avg([
                q["extraction_component_top1"]["f1"]
                for q in ext_component_top1_with_gold
            ]),
            "evaluated": len(ext_component_top1_with_gold),
        },
    }

    summary["extraction"]["false_positives_with_empty_gold"] = sum(
        q["extraction"]["fp"] for q in success_evals
        if q["explicit_empty_gold_attributes"]
    )
    if scoped_evals:
        summary["extraction"]["attribute_basis"] = "selected_branch"
        summary["extraction"]["gold_attribute_coverage"] = _gold_attribute_coverage(
            scoped_evals, "extraction",
        )
        component_correct = [
            q for q in scoped_evals if q["extraction_component_top1"]["component_top1_correct"]
        ]
        with_top1_attributes = [
            q for q in component_correct
            if q["extraction_component_top1"]["attribute_basis"] == "top1_component"
        ]
        conditioned = summary["extraction_component_top1"]
        conditioned.update({
            "attribute_basis": "top1_component",
            "component_top1_correct": len(component_correct),
            "attribute_basis_counts": dict(Counter(
                q["extraction_component_top1"]["attribute_basis"] for q in component_correct
            )),
            "gold_attribute_coverage": _gold_attribute_coverage(with_top1_attributes, "extraction_component_top1"),
        })
        if not ext_component_top1_with_gold:
            conditioned.update(avg_precision=None, avg_recall=None, avg_f1=None)
    return summary


def _build_summary(
    per_query: list[dict],
    results: list[dict],
    *,
    is_chunk_mode: bool,
    semantic_baseline: bool = False,
) -> dict:

    # Filter successful queries for aggregation
    success_evals = [q for q in per_query if q["status"] == "success"]

    # Aggregate disambiguation hit@1
    dis_with_gold = [q for q in success_evals if q["disambiguation"]["total"] > 0]
    candidate_recall_with_gold = [
        q for q in success_evals if q.get("candidate_recall", {}).get("total", 0) > 0
    ]
    answer_diagnostics = _disambiguation_answer_diagnostics(results)

    health_items = [q["pipeline_health"] for q in success_evals]

    include_chain_kg = not semantic_baseline and (
        not results or any(not _is_semantic_baseline(row) for row in results)
    )
    chain_health = {}
    stage_summary = {}
    if include_chain_kg:
        stage_summary = _summarize_chain_kg_stages([q for q in success_evals if "sinapi_class" in q])
        chain_health["avg_component_resolution_rate"] = _avg([
            item["component_resolution_rate"] for item in health_items
            if "component_resolution_rate" in item
        ])

    summary = {
        **stage_summary,
        "disambiguation": {
            "avg_chunk_hit_at_k": _avg([
                q["disambiguation"]["chunk_hit_at_k"] for q in dis_with_gold
            ]),
            "avg_chunk_hit_at_1": _avg([
                q["disambiguation"]["chunk_hit_at_1"] for q in dis_with_gold
            ]),
            "disambiguation_top_k": (
                sorted({
                    q["disambiguation"].get("k", 1)
                    for q in dis_with_gold
                })
            ),
            "evaluated": len(dis_with_gold),
            **answer_diagnostics,
        },
        "candidate_recall": {
            "avg_candidate_recall_at_k": _avg([
                q["candidate_recall"]["candidate_recall_at_k"]
                for q in candidate_recall_with_gold
            ]),
            "candidate_top_k": (
                sorted({
                    q["candidate_recall"].get("k", 0)
                    for q in candidate_recall_with_gold
                })
            ),
            "evaluated": len(candidate_recall_with_gold),
        },
        "pipeline_health": {
            **chain_health,
            "avg_candidate_retrieval_rate": _avg([
                item["candidate_retrieval_rate"] for item in health_items
            ]),
            "avg_disambiguation_answer_rate": _avg([
                item["disambiguation_answer_rate"] for item in health_items
            ]),
            "evaluated": len(health_items),
        },
    }

    summary["final_code_quality"] = _final_code_quality_summary(success_evals)

    # Compute token usage statistics
    token_stats = _compute_token_usage_stats(results)
    if token_stats:
        summary["token_usage"] = token_stats

    return summary


def _gold_attribute_coverage(evals, field):
    coverage = Counter(q["gold_attribute_coverage"] for q in evals)
    explicit_empty = [q[field] for q in evals if q["gold_attribute_coverage"] == "explicit_empty"]
    return {
        "queries": len(evals),
        "annotated_queries": coverage["annotated"],
        "explicit_empty_queries": coverage["explicit_empty"],
        "explicit_empty_queries_with_predictions": sum(q["fp"] > 0 for q in explicit_empty),
        "false_positives_with_empty_gold": sum(q["fp"] for q in explicit_empty),
        "unavailable_queries": coverage["unavailable"],
        "predictions_without_gold_reference": sum(
            q[field]["predictions_without_gold_reference"]
            for q in evals if q["gold_attribute_coverage"] == "unavailable"
        ),
    }


def _group_summary(results: list[dict], evals: list[dict], *, semantic_baseline: bool) -> dict:
    return {
        "total_queries": len(results),
        "successful_queries": sum(
            1 for item in evals if item.get("status") == "success"
        ),
        "summary": _build_summary(
            evals,
            results,
            is_chunk_mode=any(r.get("chunk_id") for r in results),
            semantic_baseline=semantic_baseline,
        ),
    }


def _compute_summary_by_project(
    results: list[dict], per_query: list[dict], *, semantic_baseline: bool = False,
) -> dict:
    eval_by_id = {
        item.get("query_id"): item
        for item in per_query
        if isinstance(item, dict)
    }
    grouped: dict[str, dict[str, object]] = {}

    for result in results:
        project = _project_group(result)
        source_type = _source_type_group(result)
        source_name = _source_name_group(result)
        query_id = result.get("query_id") or result.get("chunk_id", "unknown")

        project_group = grouped.setdefault(
            project,
            {"results": [], "evals": [], "source_types": {}},
        )
        project_results = project_group["results"]
        project_evals = project_group["evals"]
        source_types = project_group["source_types"]

        eval_item = eval_by_id.get(query_id) or evaluate_single(result, semantic_baseline=semantic_baseline)
        project_results.append(result)
        project_evals.append(eval_item)

        source_group = source_types.setdefault(
            source_type,
            {"results": [], "evals": [], "source_names": {}},
        )
        source_group["results"].append(result)
        source_group["evals"].append(eval_item)

        source_names = source_group["source_names"]
        source_name_group = source_names.setdefault(source_name, {"results": [], "evals": []})
        source_name_group["results"].append(result)
        source_name_group["evals"].append(eval_item)

    summary_by_project = {}
    for project, project_group in sorted(grouped.items()):
        project_results = project_group["results"]
        project_evals = project_group["evals"]
        source_types = project_group["source_types"]

        project_summary = _group_summary(project_results, project_evals, semantic_baseline=semantic_baseline)
        project_summary["summary_by_source_type"] = {}
        for source_type, source_group in sorted(source_types.items()):
            source_summary = _group_summary(
                source_group["results"], source_group["evals"], semantic_baseline=semantic_baseline,
            )
            source_summary["summary_by_source_name"] = {
                source_name: _group_summary(
                    source_name_group["results"], source_name_group["evals"], semantic_baseline=semantic_baseline,
                )
                for source_name, source_name_group in sorted(
                    source_group["source_names"].items()
                )
            }
            project_summary["summary_by_source_type"][source_type] = source_summary
        summary_by_project[project] = project_summary

    return summary_by_project


def _compute_summary_by_origin_project(
    results: list[dict], per_query: list[dict], *, semantic_baseline: bool = False,
) -> dict:
    eval_by_id = {
        item.get("query_id"): item
        for item in per_query
        if isinstance(item, dict)
    }
    grouped: dict[str, dict[str, object]] = {}

    for result in results:
        query_id = result.get("query_id") or result.get("chunk_id", "unknown")
        eval_item = eval_by_id.get(query_id) or evaluate_single(result, semantic_baseline=semantic_baseline)

        project_seen_for_result: set[str] = set()
        for membership in _origin_source_memberships(result):
            project = membership["project_name"]
            source_type = membership["source_type"]
            source_name = membership["source_name"]

            project_group = grouped.setdefault(
                project,
                {"results": [], "evals": [], "source_types": {}},
            )
            if project not in project_seen_for_result:
                project_group["results"].append(result)
                project_group["evals"].append(eval_item)
                project_seen_for_result.add(project)

            source_types = project_group["source_types"]
            source_group = source_types.setdefault(
                source_type,
                {"results": [], "evals": [], "source_names": {}},
            )
            source_group["results"].append(result)
            source_group["evals"].append(eval_item)

            source_names = source_group["source_names"]
            source_name_group = source_names.setdefault(source_name, {"results": [], "evals": []})
            source_name_group["results"].append(result)
            source_name_group["evals"].append(eval_item)

    summary_by_origin_project = {}
    for project, project_group in sorted(grouped.items()):
        project_results = project_group["results"]
        project_evals = project_group["evals"]
        source_types = project_group["source_types"]

        project_summary = _group_summary(project_results, project_evals, semantic_baseline=semantic_baseline)
        project_summary["summary_by_source_type"] = {}
        for source_type, source_group in sorted(source_types.items()):
            source_summary = _group_summary(
                source_group["results"], source_group["evals"], semantic_baseline=semantic_baseline,
            )
            source_summary["summary_by_source_name"] = {
                source_name: _group_summary(
                    source_name_group["results"], source_name_group["evals"], semantic_baseline=semantic_baseline,
                )
                for source_name, source_name_group in sorted(
                    source_group["source_names"].items()
                )
            }
            project_summary["summary_by_source_type"][source_type] = source_summary
        summary_by_origin_project[project] = project_summary

    return summary_by_origin_project


def evaluate_experiment(results_dir: str | Path, *, semantic_baseline: bool = False) -> dict:
    """
    Load all results from a directory, evaluate each, and aggregate metrics.

    Returns:
        {
            "experiment_dir": str,
            "total_queries": int,
            "successful_queries": int,
            "summary": {...},
            "summary_by_project": {
                "project": {
                    "total_queries": int,
                    "successful_queries": int,
                    "summary": {...},
                    "summary_by_source_type": {
                        "source_type": {
                            "total_queries": int,
                            "successful_queries": int,
                            "summary": {...},
                            "summary_by_source_name": {
                                "source_name": {
                                    "total_queries": int,
                                    "successful_queries": int,
                                    "summary": {...}
                                }
                            }
                        }
                    }
                }
            },
            "per_query": [...]
        }
    """
    manifest = _result_manifest(results_dir)
    semantic_baseline = semantic_baseline or _manifest_is_semantic_baseline(manifest)
    rows = report_inputs(Path(results_dir), manifest["inputs"]) if manifest is not None else None
    results = list(rows.values()) if rows is not None else load_results(results_dir)
    per_query = [evaluate_single(r, semantic_baseline=semantic_baseline) for r in results]
    successful = sum(1 for q in per_query if q["status"] == "success")
    is_chunk_mode = any(r.get("chunk_id") for r in results)
    summary = _build_summary(
        per_query, results, is_chunk_mode=is_chunk_mode, semantic_baseline=semantic_baseline,
    )
    summary_by_project = _compute_summary_by_project(results, per_query, semantic_baseline=semantic_baseline)
    summary_by_origin_project = _compute_summary_by_origin_project(
        results, per_query, semantic_baseline=semantic_baseline,
    )

    report = {
        "experiment_dir": str(results_dir),
        "total_queries": len(results),
        "successful_queries": successful,
        "is_chunk_mode": is_chunk_mode,
        "summary": summary,
        "summary_by_project": summary_by_project,
        "summary_by_origin_project": summary_by_origin_project,
        "per_query": per_query,
    }
    if manifest is not None:
        add_planned_summary(report, manifest["inputs"], rows, manifest["final_top_k"])
    return report


# ---------------------------------------------------------------------------
# Report printer
# ---------------------------------------------------------------------------

def _print_chain_kg_summary(s: dict) -> None:
    sinapi_cls = s["sinapi_class"]
    print(f"\n  SINAPI CLASS (n={sinapi_cls['evaluated']})")
    if sinapi_cls["evaluated"] > 0:
        print(f"    Avg Precision : {sinapi_cls['avg_precision']:.1%}")
        print(f"    Avg Recall    : {sinapi_cls['avg_recall']:.1%}")
        print(f"    Avg F1        : {sinapi_cls['avg_f1']:.1%}")
    if "sinapi_class_top1" in s:
        sinapi_top1 = s["sinapi_class_top1"]
        sinapi_hit = s.get("sinapi_class_hit") or {}
        print(f"    Top-1 F1      : {sinapi_top1['avg_f1']:.1%}")
        print(f"    Hit@K         : {sinapi_hit.get('avg_hit_rate', 0.0):.1%}")

    functional_group = s["functional_group"]
    print(f"\n  FUNCTIONAL GROUP (n={functional_group['evaluated']})")
    if "functional_group_top1" in s:
        fg_top1 = s["functional_group_top1"]
        fg_hit = s.get("functional_group_hit") or {}
        print(f"    Top-1 F1      : {fg_top1['avg_f1']:.1%}")
        print(f"    Hit@K         : {fg_hit.get('avg_hit_rate', 0.0):.1%}")
    if functional_group["evaluated"] > 0:
        print(f"    List Precision: {functional_group['avg_precision']:.1%}")
        print(f"    List Recall   : {functional_group['avg_recall']:.1%}")
        print(f"    List F1       : {functional_group['avg_f1']:.1%} (secondary)")

    caderno = s["caderno"]
    print(f"\n  CADERNO (n={caderno['evaluated']})")
    if "caderno_top1" in s:
        caderno_top1 = s["caderno_top1"]
        caderno_hit = s.get("caderno_hit") or {}
        print(f"    Top-1 F1      : {caderno_top1['avg_f1']:.1%}")
        print(f"    Hit@K         : {caderno_hit.get('avg_hit_rate', 0.0):.1%}")
    if caderno["evaluated"] > 0:
        print(f"    List Precision: {caderno['avg_precision']:.1%}")
        print(f"    List Recall   : {caderno['avg_recall']:.1%}")
        print(f"    List F1       : {caderno['avg_f1']:.1%} (secondary)")

    comp = s["component"]
    print(f"\n  COMPONENT (n={comp['evaluated']})")
    if "component_top1" in s:
        comp_top1 = s["component_top1"]
        comp_hit = s.get("component_hit") or {}
        print(f"    Top-1 F1      : {comp_top1['avg_f1']:.1%}")
        print(f"    Hit@K         : {comp_hit.get('avg_hit_rate', 0.0):.1%}")
    if comp["evaluated"] > 0:
        print(f"    List Precision: {comp['avg_precision']:.1%}")
        print(f"    List Recall   : {comp['avg_recall']:.1%}")
        print(f"    List F1       : {comp['avg_f1']:.1%} (secondary)")

    # Extraction
    ext = s["extraction"]
    print(f"\n  EXTRACTION (n={ext['evaluated']})")
    if ext["evaluated"] > 0:
        print(f"    Avg Precision : {ext['avg_precision']:.1%}")
        print(f"    Avg Recall    : {ext['avg_recall']:.1%}")
        print(f"    Avg F1        : {ext['avg_f1']:.1%}")
    if "extraction_component_top1" in s:
        ext_top1 = s["extraction_component_top1"]
        top1_f1 = ext_top1["avg_f1"]
        print(
            f"    F1 when component top-1 is correct "
            f"(n={ext_top1['evaluated']}): {format(top1_f1, '.1%') if top1_f1 is not None else 'n/a'}"
        )
        if "attribute_basis_counts" in ext_top1:
            bases = ext_top1["attribute_basis_counts"]
            print(f"    Correct component top-1 with recorded branch attributes: "
                  f"{bases.get('top1_component', 0)}/{ext_top1['component_top1_correct']}")
    if "gold_attribute_coverage" in ext:
        coverage = ext["gold_attribute_coverage"]
        print(f"    Predictions with explicit empty gold: "
              f"{coverage['explicit_empty_queries_with_predictions']}/{coverage['explicit_empty_queries']} queries "
              f"({coverage['false_positives_with_empty_gold']} attributes)")
        print(f"    Gold attributes unavailable: {coverage['unavailable_queries']}/{coverage['queries']} queries")


def _print_chain_kg_query(q: dict) -> None:
    sinapi_cls = q["sinapi_class"]
    print(f"    sinapi_class: P={sinapi_cls['precision']:.2f} "
          f"R={sinapi_cls['recall']:.2f} F1={sinapi_cls['f1']:.2f} "
          f"(tp={sinapi_cls['tp']} fp={sinapi_cls['fp']} fn={sinapi_cls['fn']} "
          f"gold={sinapi_cls['gold_total']} pred={sinapi_cls['pred_total']})")

    functional_group = q["functional_group"]
    print(f"    functional_group: P={functional_group['precision']:.2f} "
          f"R={functional_group['recall']:.2f} F1={functional_group['f1']:.2f} "
          f"(tp={functional_group['tp']} fp={functional_group['fp']} "
          f"fn={functional_group['fn']} gold={functional_group['gold_total']} "
          f"pred={functional_group['pred_total']})")

    caderno = q["caderno"]
    print(f"    caderno: P={caderno['precision']:.2f} "
          f"R={caderno['recall']:.2f} F1={caderno['f1']:.2f} "
          f"(tp={caderno['tp']} fp={caderno['fp']} fn={caderno['fn']} "
          f"gold={caderno['gold_total']} pred={caderno['pred_total']})")

    comp = q["component"]
    comp_top1 = q.get("component_top1") or {}
    comp_hit = q.get("component_hit") or {}
    print(f"    component: top1_f1={comp_top1.get('f1', 0.0):.2f} "
          f"hit={comp_hit.get('hit_rate', 0.0):.2f} "
          f"list_f1={comp['f1']:.2f} "
          f"(tp={comp['tp']} fp={comp['fp']} fn={comp['fn']} "
          f"gold={comp['gold_total']} pred={comp['pred_total']})")

    ext = q["extraction"]
    if ext["precision"] is None:
        print(f"    ext: gold attributes unavailable "
              f"(predicted={ext['predictions_without_gold_reference']})")
    else:
        print(f"    ext: P={ext['precision']:.2f} R={ext['recall']:.2f} F1={ext['f1']:.2f} "
              f"(tp={ext['tp']} fp={ext['fp']} fn={ext['fn']})")


def print_report(evaluation: dict) -> None:
    """Print a formatted evaluation report to stdout."""
    s = evaluation["summary"]
    print("=" * 60)
    print(f"  Evaluation Report: {evaluation['experiment_dir']}")
    print(f"  Queries: {evaluation['successful_queries']}/{evaluation['total_queries']} successful")
    print("=" * 60)

    if "sinapi_class" in s:
        _print_chain_kg_summary(s)

    # Disambiguation
    dis = s["disambiguation"]
    dis_top_k_values = dis.get("disambiguation_top_k") or [1]
    dis_top_k_label = (
        str(dis_top_k_values[0])
        if len(dis_top_k_values) == 1
        else ",".join(str(value) for value in dis_top_k_values)
    )
    print(
        f"\n  DISAMBIGUATION CHUNK HIT@{dis_top_k_label} "
        f"(n={dis['evaluated']}, no_answer={dis['no_answer_count']})"
    )
    if dis["evaluated"] > 0:
        print(f"    Avg Hit@K     : {dis['avg_chunk_hit_at_k']:.1%}")
        if dis.get("avg_chunk_hit_at_1") != dis.get("avg_chunk_hit_at_k"):
            print(f"    Avg Hit@1     : {dis['avg_chunk_hit_at_1']:.1%}")
    print(f"    No answer     : {dis.get('total_no_answer_count', dis['no_answer_count'])}")
    print(f"      Empty pipeline result       : {dis.get('empty_pipeline_result_count', 0)}")
    print(f"      Missing disambiguation      : {dis.get('missing_disambiguation_count', 0)}")
    print(
        "      Empty disambiguation result: "
        f"{dis.get('empty_disambiguation_candidates_count', 0)}"
    )

    quality = s.get("final_code_quality")
    if quality is not None:
        print(f"\n  FINAL CODE QUALITY (n={quality['evaluated']}, answered={quality['answered_count']}, empty={quality['empty_count']})")
        print(f"    Returned      : {quality['returned_count']}")
        print(f"    Acceptable    : {quality['acceptable_count']}")
        print(f"    Unacceptable  : {quality['unacceptable_count']}")
        for label, key in [("Micro", "micro_acceptance_ratio"), ("Macro", "macro_acceptance_ratio")]:
            ratio = quality[key]
            formatted = f"{ratio:.1%}" if ratio is not None else "N/A"
            print(f"    {label} ratio   : {formatted}")

    candidate_recall = s.get("candidate_recall") or {}
    candidate_top_k_values = candidate_recall.get("candidate_top_k") or []
    candidate_top_k_label = (
        str(candidate_top_k_values[0])
        if len(candidate_top_k_values) == 1
        else ",".join(str(value) for value in candidate_top_k_values)
    )
    print(
        f"\n  CANDIDATE RECALL@{candidate_top_k_label or 'K'} "
        f"(n={candidate_recall.get('evaluated', 0)})"
    )
    if candidate_recall.get("evaluated", 0) > 0:
        print(
            "    Avg Recall@K  : "
            f"{candidate_recall.get('avg_candidate_recall_at_k', 0.0):.1%}"
        )

    health = s["pipeline_health"]
    print(f"\n  PIPELINE HEALTH (n={health['evaluated']})")
    if health["evaluated"] > 0:
        if "avg_component_resolution_rate" in health:
            print(f"    Component resolution : {health['avg_component_resolution_rate']:.1%}")
        print(f"    Candidate retrieval  : {health['avg_candidate_retrieval_rate']:.1%}")
        print(f"    Disambiguation answer: {health['avg_disambiguation_answer_rate']:.1%}")

    print("\n" + "=" * 60)

    # Per-query detail
    print("\n  PER-QUERY DETAIL:")
    for q in evaluation["per_query"]:
        label = q.get("query_id", "unknown")
        print(f"\n  [{label}] status={q['status']}")
        if q["status"] != "success":
            continue

        n_pipe = q.get("pipeline_count", 0)
        n_gold = q.get("gold_count", 0)
        print(f"    items: pipeline={n_pipe} gold={n_gold}")

        if "sinapi_class" in q:
            _print_chain_kg_query(q)

        dis = q["disambiguation"]
        print(f"    dis: chunk_hit@{dis.get('k', 1)}={dis['chunk_hit_at_k']:.2f} "
              f"chunk_hit@1={dis['chunk_hit_at_1']:.2f} "
              f"(hits={dis['hits']}/{dis['total']} gold={dis['gold_codes']} pred={dis['pred_codes']})")

        candidate_recall = q.get("candidate_recall") or {}
        print(
            f"    candidate_recall@{candidate_recall.get('k', 0)}="
            f"{candidate_recall.get('candidate_recall_at_k', 0.0):.2f} "
            f"(hits={candidate_recall.get('hits', 0)}/"
            f"{candidate_recall.get('total', 0)})"
        )

        health = q["pipeline_health"]
        component_health = ""
        if "component_resolution_rate" in health:
            component_health = f"component={health['component_resolution_rate']:.2f} "
        print(
            f"    health: {component_health}"
            f"candidates={health['candidate_retrieval_rate']:.2f} "
            f"disamb={health['disambiguation_answer_rate']:.2f}"
        )

    # Token usage section
    if "token_usage" in s:
        tk = s["token_usage"]
        print(f"\n  TOKEN USAGE (n={tk['queries_with_token_data']})")
        for key, label in [
            ("input_tokens", "Input tokens"),
            ("output_tokens", "Output tokens"),
            ("reasoning_tokens", "Reasoning tokens"),
            ("total_tokens", "Total tokens"),
            ("llm_calls", "LLM calls"),
        ]:
            d = tk[key]
            print(f"    {label:18s}: total={d['total']:>10,}  "
                  f"mean={d['mean']:>10,.2f}  std={d['std']:>10,.2f}")

    print("\n" + "=" * 60)
