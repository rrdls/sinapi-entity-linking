import json

import pytest
from openai.lib._pydantic import to_strict_json_schema

import decision_audit
from chain_kg import pipeline as kg
from decision_audit import APPROVED_PROFILE, capture_parsed, diagnostic_prompt, diagnostic_schema
from evaluation_kg.campaign_response import completion_status, response_model, response_profile
from selection_schema import closed_selection_schema


def test_selector_preserves_choices_and_records_an_empty_selection():
    model = closed_selection_schema(kg.SinapiClassClassificationResult, kg.SinapiClassCandidate, codigo=["INHI"])
    schema = diagnostic_schema(model, profile=APPROVED_PROFILE)
    wire = to_strict_json_schema(schema)
    fields = wire["$defs"]["ClosedCandidate"]["properties"]
    assert fields["codigo"]["enum"] == ["INHI"]
    assert "motivo_da_escolha" in fields and "rationale" not in fields

    diagnostic = {"informacoes_ausentes": [], "motivos_de_nao_selecao": [], "motivo_da_selecao_vazia": "Falta o objeto."}
    empty = schema.model_validate({"classes": [], "diagnostico": diagnostic})
    audit = {}
    capture_parsed(audit, empty, None, attributes=False, profile=APPROVED_PROFILE)
    assert audit["diagnostic"] == diagnostic
    assert audit["diagnostic_issues"] == []
    assert empty._decision_audit is audit

    selected = schema.model_validate({
        "classes": [{"codigo": "INHI", "trecho": "tubo", "motivo_da_escolha": "É uma tubulação."}],
        "diagnostico": diagnostic,
    })
    capture_parsed(audit, selected, None, attributes=False, profile=APPROVED_PROFILE)
    assert selected.classes[0].rationale == "É uma tubulação."
    assert audit["structured_response"]["classes"][0]["motivo_da_escolha"] == "É uma tubulação."
    assert audit["diagnostic_issues"] == [{"reason": "motivo_da_selecao_vazia_com_indicacao"}]


@pytest.mark.parametrize("name", ["DisambiguationResultTop1", "BaselineRerankResultTop1"])
def test_final_keeps_functional_outcome_with_invalid_or_absent_diagnostic(name):
    model = response_model(name, APPROVED_PROFILE)
    wire = {"name": name, "schema": to_strict_json_schema(model)}
    assert response_profile(name, wire) == APPROVED_PROFILE
    assert set(wire["schema"]["properties"]) == {"candidates", "justificativa_geral"}
    assert wire["schema"]["properties"]["candidates"]["maxItems"] == 1
    for value, expected in (
        ({"candidates": []}, (200, None)),
        ({"candidates": [], "justificativa_geral": 17}, (200, None)),
        ({"candidates": 17, "justificativa_geral": "Texto"}, (502, "invalid_functional_schema")),
    ):
        completion = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(value)}}]}
        assert completion_status(200, completion, wire) == expected


def test_component_names_the_choice_field_without_rewriting_service_text(monkeypatch):
    monkeypatch.setattr(decision_audit, "CAMPAIGN_PROMPT_PROFILE", APPROVED_PROFILE)
    text = "Luva de PVC e rationale."
    prompt = kg.CLASS_COMPONENT_RESOLUTION_PROMPT.format(classe_codigo="INHI", product_text=text, components="LUVA")
    rendered = diagnostic_prompt(prompt, ("caderno", "componente", "grupo_funcional_id"))
    assert text in rendered
    assert "12. Em motivo_da_escolha," in rendered and "12. Em rationale," not in rendered
    assert diagnostic_prompt(prompt, (), attributes=True) == prompt
