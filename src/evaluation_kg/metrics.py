"""
Pure metric functions for evaluating SINAPI pipeline results.

Each function operates on a single example (gold vs predicted) and returns
a structured result. No side effects, no I/O.
"""

from __future__ import annotations

import re
import unicodedata


# ---------------------------------------------------------------------------
# Normalization helpers
# ---------------------------------------------------------------------------

def _normalize(value: str | None) -> str:
    """Normalize minor formatting differences for comparison."""
    if value is None:
        return ""
    s = str(value).strip().upper()
    # Remove accents (NFD decomposition, strip combining chars)
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"\s+", " ", s)
    return s


def _normalize_attribute_value(value: str | None) -> str:
    """Normalize attribute values for metric comparison."""
    return re.sub(r"\s+", "", _normalize(value))


# ---------------------------------------------------------------------------
# 1. Classification Accuracy
# ---------------------------------------------------------------------------

def classification_accuracy(
    gold: dict | None,
    predicted: dict | None,
) -> dict:
    """
    Compare gold vs predicted classification.

    Args:
        gold: {"caderno": str, "componente": str}
        predicted: {"caderno": str, "componente": str, "trecho": str}

    Returns:
        {"caderno_match": bool, "componente_match": bool, "both_match": bool}
        or {"skipped": True} if gold is None.
    """
    if gold is None:
        return {"skipped": True}

    if predicted is None:
        return {
            "caderno_match": False,
            "componente_match": False,
            "both_match": False,
        }

    caderno_match = _normalize(gold.get("caderno")) == _normalize(predicted.get("caderno"))
    gold_component = gold.get("componente")
    if isinstance(gold_component, list):
        gold_components = {_normalize(component) for component in gold_component}
    else:
        gold_components = {_normalize(gold_component)}
    comp_match = _normalize(predicted.get("componente")) in gold_components

    return {
        "caderno_match": caderno_match,
        "componente_match": comp_match,
        "both_match": caderno_match and comp_match,
    }


# ---------------------------------------------------------------------------
# 2. Extraction Precision / Recall / F1
# ---------------------------------------------------------------------------

def extraction_metrics(
    gold_attrs: dict | None,
    predicted_attrs: dict | None,
) -> dict:
    """
    Compute IE-standard Precision, Recall, F1 over extracted attributes.

    Semantics (standard Information Extraction):
      - TP: key exists in both, normalized values match
      - FP: key only in predicted (model "invented") OR key in both but mismatch
      - FN: key only in gold (model "forgot") OR key in both but mismatch

    Args:
        gold_attrs: dict of expected attributes {key: value}
        predicted_attrs: dict of predicted attributes {key: value}

    Returns:
        {
            "precision": float, "recall": float, "f1": float,
            "tp": int, "fp": int, "fn": int,
            "per_attribute": {key: {"gold": ..., "predicted": ..., "match": bool, "status": str}}
        }
    """
    if gold_attrs is None:
        return {"skipped": True}

    gold = gold_attrs or {}
    pred = predicted_attrs or {}

    all_keys = set(gold.keys()) | set(pred.keys())
    per_attribute = {}
    tp = fp = fn = 0

    for key in sorted(all_keys):
        g = gold.get(key)
        p = pred.get(key)

        g_norm = _normalize_attribute_value(g)
        p_norm = _normalize_attribute_value(p)

        if key in gold and key in pred:
            if g_norm == p_norm and g_norm != "":
                # True Positive
                tp += 1
                per_attribute[key] = {"gold": g, "predicted": p, "match": True, "status": "TP"}
            elif g_norm == "" and p_norm == "":
                # Both empty/null, skip (no information)
                per_attribute[key] = {"gold": g, "predicted": p, "match": True, "status": "SKIP"}
            else:
                # Key in both, values differ: FP + FN
                fp += 1
                fn += 1
                per_attribute[key] = {"gold": g, "predicted": p, "match": False, "status": "MISMATCH"}
        elif key in pred and key not in gold:
            # False Positive: model invented this key
            fp += 1
            # Skip if predicted is null/empty (no real invention)
            if p_norm == "":
                fp -= 1
                per_attribute[key] = {"gold": None, "predicted": p, "match": True, "status": "SKIP"}
            else:
                per_attribute[key] = {"gold": None, "predicted": p, "match": False, "status": "FP"}
        else:
            # False Negative: model forgot this key
            fn += 1
            if g_norm == "":
                fn -= 1
                per_attribute[key] = {"gold": g, "predicted": None, "match": True, "status": "SKIP"}
            else:
                per_attribute[key] = {"gold": g, "predicted": None, "match": False, "status": "FN"}

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "per_attribute": per_attribute,
    }


# ---------------------------------------------------------------------------
# 3. Disambiguation Hit (gold code in predicted set)
# ---------------------------------------------------------------------------

def disambiguation_hit(
    gold_code: str,
    predicted_codes: list[str],
) -> bool:
    """
    True if gold_code appears in the set of predicted codes.

    Args:
        gold_code: single ground truth SINAPI code (from budget spreadsheet)
        predicted_codes: list of predicted codes (up to 3, unranked)

    Returns:
        bool
    """
    if not gold_code or not predicted_codes:
        return False
    return str(gold_code) in {str(c) for c in predicted_codes}
