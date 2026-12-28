"""Service-level attribution and coverage of physically reported token counts."""

from collections import Counter
from statistics import mean, stdev

from evaluation_kg.benchmark_artifacts import read_result

TOKEN_FIELDS = ("input_tokens", "output_tokens", "reasoning_tokens", "total_tokens")


def reported_tokens(usage):
    if not isinstance(usage, dict):
        return {}
    details = usage.get("completion_tokens_details")
    fields = {
        "input_tokens": usage.get("prompt_tokens"),
        "output_tokens": usage.get("completion_tokens"),
        "reasoning_tokens": details.get("reasoning_tokens") if isinstance(details, dict) else None,
        "total_tokens": usage.get("total_tokens"),
    }
    values = {key: value for key, value in fields.items() if type(value) is int and value >= 0}
    if "total_tokens" not in values and {"input_tokens", "output_tokens"} <= values.keys():
        values["total_tokens"] = values["input_tokens"] + values["output_tokens"]
    return values


def attributed_usage(campaign, evidence):
    trace = read_result(campaign / evidence["trace"])
    calls = []
    for step in trace["steps"]:
        decision = step.get("decision_audit") or {}
        attempt = decision.get("interpreted_http_attempt_id")
        if attempt:
            receipt = read_result(campaign / evidence["attempts"][attempt])
            calls.append((step["step"], reported_tokens(receipt["usage"])))
    return calls


def usage_detail(measurements):
    counts = Counter(field for _, values in measurements for field in values)
    totals = {field: sum(values[field] for _, values in measurements if field in values)
              for field in counts}
    values = [fields for _, fields in measurements]
    return {
        "calls_with_any_tokens": sum(bool(fields) for fields in values),
        "calls_with_partial_tokens": sum(0 < len(fields) < len(TOKEN_FIELDS) for fields in values),
        "calls_without_tokens": sum(not fields for fields in values),
        "token_field_coverage": dict(counts), "reported_token_sums": totals,
    }


def consumption(rows):
    queries = len(rows)
    calls = [row["calls"] for row in rows]
    calls_total = sum(calls)
    result = {
        "n_com_consumo": sum(row["calls_with_any_tokens"] > 0 for row in rows),
        "n_sem_chamada": calls.count(0),
        "n_sem_telemetria_com_chamada": sum(row["calls"] > 0 and row["calls_with_any_tokens"] == 0 for row in rows),
        "chamadas_atribuidas": calls_total,
        "chamadas_com_uso": sum(row["calls_with_any_tokens"] for row in rows),
        "chamadas_com_uso_parcial": sum(row["calls_with_partial_tokens"] for row in rows),
        "chamadas_sem_uso": sum(row["calls_without_tokens"] for row in rows),
        "chamadas_total": calls_total,
        "chamadas_media": calls_total / queries if queries else None,
        "chamadas_dp_amostral": stdev(calls) if queries > 1 else None,
    }
    for field in TOKEN_FIELDS:
        observed = sum(row["token_field_coverage"].get(field, 0) for row in rows)
        complete = [row["reported_token_sums"].get(field, 0) for row in rows
                    if row["token_field_coverage"].get(field, 0) == row["calls"]]
        result.update({
            f"{field}_chamadas_informadas": observed,
            f"{field}_cobertura": observed / calls_total if calls_total else None,
            f"{field}_servicos_completos": len(complete),
            f"{field}_soma_observada": sum(row["reported_token_sums"].get(field, 0) for row in rows)
            if observed or not calls_total else None,
            f"{field}_total": sum(complete) if len(complete) == queries else None,
            f"{field}_media": mean(complete) if complete else None,
            f"{field}_dp_amostral": stdev(complete) if len(complete) > 1 else None,
        })
    return result
