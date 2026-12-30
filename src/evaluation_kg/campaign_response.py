"""Classify archived completions using the functional models used by the SDK."""

from functools import lru_cache
import json
import math

from pydantic import ValidationError


def response_profile(stage, schema):
    from decision_audit import APPROVED_PROFILE

    fields = schema.get("schema", {}).get("properties", {})
    diagnostic = fields.get("diagnostico", {}).get("properties", {})
    if ("justificativa_geral" in fields or "motivos_de_nao_selecao" in diagnostic
            or stage == "AttributeResolutionResult" and "diagnostico" not in fields and "attributes" in fields):
        return APPROVED_PROFILE
    return None


@lru_cache(maxsize=32)
def response_model(stage, profile=None):
    from chain_kg import pipeline as kg
    from decision_audit import diagnostic_schema
    from semantic_baseline import pipeline as baseline

    models = {
        "SinapiClassClassificationResult": kg.SinapiClassClassificationResult,
        "FunctionalGroupClassificationResult": kg.FunctionalGroupClassificationResult,
        "CadernoClassificationResult": kg.CadernoClassificationResult,
        "ClassComponentResolutionResult": kg.ClassComponentResolutionResult,
        "AttributeResolutionResult": kg.AttributeResolutionResult,
        "DisambiguationResultTop1": kg._disambiguation_result_model(1),
        "BaselineRerankResultTop1": baseline._baseline_rerank_result_model(1),
    }
    model = models.get(stage)
    # Closed selections constrain the wire schema only. Their runtime fields
    # inherit the functional models and permit reporting an inadmissible choice.
    return diagnostic_schema(model, attributes=stage == "AttributeResolutionResult", profile=profile) if model else None


def completion_status(status, payload, schema=None, *, functional=True):
    if status != 200:
        return status, None
    error = payload.get("error")
    choices = payload.get("choices") or []
    if not isinstance(choices, list) or not all(isinstance(item, dict) for item in choices):
        return 502, "invalid_completion"
    if not error:
        for item in choices:
            if item.get("finish_reason") == "error":
                error = item.get("error") or {"message": "Erro na geração."}
                break
    if error:
        code = error.get("code") if isinstance(error, dict) else None
        return (code if isinstance(code, int) and 400 <= code < 600 else 502), "provider_error"
    if any(item.get("finish_reason") == "length" for item in choices):
        return 422, "generation_limit"
    if len(choices) != 1:
        return 502, "missing_completion"
    message = choices[0].get("message") or {}
    if not isinstance(message, dict):
        return 502, "invalid_completion"
    if message.get("refusal") or choices[0].get("finish_reason") == "content_filter":
        return 422, "provider_refusal"
    content = message.get("content")
    try:
        value = json.loads(content)
    except (TypeError, ValueError):
        return 502, "invalid_completion"
    if not functional or schema is None:
        return (200, None) if isinstance(value, dict) else (502, "invalid_completion")
    if schema is not None:
        stage = schema.get("name") or schema.get("schema", {}).get("title")
        model = response_model(stage, response_profile(stage, schema))
        if model is not None:
            try:
                model.model_validate_json(content)
            except ValidationError:
                return 502, "invalid_functional_schema"
            return 200, None
        # A wire-only schema is used by the transport's isolated test adapters.
        from jsonschema import Draft202012Validator

        if not Draft202012Validator(schema["schema"]).is_valid(value):
            return 502, "invalid_functional_schema"
    return (200, None) if isinstance(value, dict) else (502, "invalid_functional_schema")


def completion_usage(payload):
    usage = payload.get("usage")
    return usage if isinstance(usage, dict) else {}


def recorded_cost(status, failure, usage, bound, *, conservative=False):
    cost = usage.get("cost")
    if type(cost) in (int, float) and math.isfinite(cost) and cost >= 0:
        return cost, "reported", cost
    if not conservative and status in (400, 401, 402, 403, 404, 422, 429) and not usage and failure not in (
        "generation_limit", "provider_refusal",
    ):
        return None, "not_charged", 0
    return None, "unknown", bound
