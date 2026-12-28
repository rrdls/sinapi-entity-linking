"""Final single-service decisions, including every scheduled unit in accuracy."""
from collections import Counter


def _code(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    return str(value).strip() or None


def inadmissible_codes(item):
    """Identify a rejected indication, distinct from an externally validated code."""
    decision = item.get("disambiguation")
    pool = item.get("candidates")
    codes = item.get("invalid_disambiguation_codes")
    if (not isinstance(decision, dict) or decision.get("candidates") != []
            or not isinstance(pool, list) or not pool or not isinstance(codes, list) or len(codes) != 1):
        return []
    offered = {_code(c.get("code", c.get("codigo_sinapi"))) for c in pool}
    code = codes[0]
    return [code] if isinstance(code, str) and code == code.strip() and code not in offered else []


def _decision(result):
    if result is None:
        return "missing_result", None
    if result.get("status") != "success":
        return "execution_error", None
    products = result.get("pipeline_result")
    if products == []:
        return "empty", None
    if not isinstance(products, list) or len(products) != 1 or not isinstance(products[0], dict):
        return "invalid_output", None
    dis = products[0].get("disambiguation")
    if "disambiguation" in products[0] and dis is None and products[0].get("candidates") == []:
        return "empty", None
    choices = dis.get("candidates") if isinstance(dis, dict) else None
    if not isinstance(choices, list) or len(choices) > 1:
        return "invalid_output", None
    if not choices:
        return ("invalid_output" if products[0].get("invalid_disambiguation_codes") else "empty"), None
    choice = choices[0]
    if not isinstance(choice, dict) or choice.get("code") is None:
        return "invalid_output", None
    code = _code(choice["code"])
    pool = products[0].get("candidates")
    if isinstance(pool, list) and code not in {
        _code(c.get("code") if "code" in c else c.get("codigo_sinapi"))
        for c in pool if isinstance(c, dict)
    }:
        return "invalid_output", None
    return ("answered", code) if code else ("invalid_output", None)


def summarize_service_decisions(results: list[dict], gold_by_id: dict[str, list[dict]]) -> dict:
    """Evaluate one code against alternatives of its own target, never sibling gold."""
    acceptable = {}
    for identifier, items in gold_by_id.items():
        if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
            raise ValueError(f"Expected one gold item: {identifier}")
        options = items[0].get("gold_disambiguation")
        if not isinstance(options, list):
            raise ValueError(f"Missing code alternatives: {identifier}")
        if any(not isinstance(c, dict) or _code(c.get("code")) is None for c in options):
            raise ValueError(f"Invalid code alternative: {identifier}")
        codes = {_code(c["code"]) for c in options}
        if not codes:
            raise ValueError(f"Missing code alternatives: {identifier}")
        acceptable[identifier] = codes
    indexed = {}
    for result in results:
        identifier = result.get("query_id") or result.get("chunk_id")
        if identifier not in acceptable or identifier in indexed:
            raise ValueError(f"Unexpected or duplicate result ID: {identifier}")
        indexed[identifier] = result
    details = []
    for identifier, codes in acceptable.items():
        outcome, code = _decision(indexed.get(identifier))
        if outcome == "answered":
            outcome = "correct" if code in codes else "incorrect"
        details.append({"query_id": identifier, "outcome": outcome, "returned_code": code})
    counts = Counter(q["outcome"] for q in details)
    planned = len(acceptable)
    answered = counts["correct"] + counts["incorrect"]
    summary = {"planned": planned, "answered": answered,
               **{k: counts[k] for k in ("correct", "incorrect", "empty", "invalid_output", "execution_error", "missing_result")},
               "accuracy": round(counts["correct"] / planned, 4) if planned else None,
               "answered_accuracy": round(counts["correct"] / answered, 4) if answered else None}
    return {"summary": summary, "per_service": details}
