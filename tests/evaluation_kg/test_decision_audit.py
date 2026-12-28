import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from jsonschema import Draft202012Validator
from langchain_openai import ChatOpenAI

from chain_kg import pipeline as kg
from decision_audit import (
    ACTIVE_CALL,
    KG_STAGES,
    audit_of,
    capture_parsed,
    diagnostic_schema,
    structured_with_diagnostics,
)
from selection_schema import closed_selection_schema
from semantic_baseline import pipeline as baseline
from test_independent_transport import load_executor


# Synthetic descriptions and receipts used in the documented examples.
DIAGNOSTIC = {
    "justificativa": "O objeto descrito coincide com o candidato.",
    "informacoes_ausentes": [],
    "avaliacoes": [{
        "referencias": [["123"]],
        "categoria": "menos_diretamente_sustentada",
        "motivo": "Há informação parcial sobre a dimensão.",
        "evidencias": ["tubo"],
    }],
}
CHOICE = {"code": "123", "description": "Tubo", "justification": "O objeto coincide."}


def parsed(base, functional, diagnostic=DIAGNOSTIC, *, attributes=False):
    result = diagnostic_schema(base, attributes=attributes).model_validate(
        {**functional, "diagnostico": diagnostic}
    )
    capture_parsed({"stage": "offline", "call_id": "fixture", "http_attempts": []}, result, None,
                   attributes=attributes)
    return result


def operations(result, index=0):
    return audit_of(result)["program_checks"][index]["operations"]


def test_class_checks_rejection_correction_and_duplicate_without_using_diagnosis():
    rows = [{"codigo": code, "trecho": "instalação"} for code in (" inhi ", "INHI", "PARE")]
    result = parsed(kg.SinapiClassClassificationResult, {"classes": rows},
                    {**DIAGNOSTIC, "avaliacoes": None})
    legacy = kg.SinapiClassClassificationResult(classes=rows)
    filtered = kg._filter_sinapi_class_result(result, allowed_codes={"INHI", "INEL"})
    assert filtered.model_dump() == kg._filter_sinapi_class_result(
        legacy, allowed_codes={"INHI", "INEL"}
    ).model_dump()
    assert [event["status"] for event in operations(filtered)] == ["corrected", "deduplicated", "rejected"]
    assert audit_of(filtered)["selection"] == {
        "identity_fields": ("codigo",), "offered": [("INEL",), ("INHI",)],
        "indicated": [(" inhi ",), ("INHI",), ("PARE",)], "not_indicated": [("INEL",)],
        "accepted": [("INHI",)], "without_individual_assessment": [("INEL",), ("INHI",)],
    }
    assert audit_of(filtered)["diagnostic_status"] == "incomplete_or_inconsistent"


def test_group_caderno_and_component_program_checks():
    group_rows = [
        {"classe": "INHI", "grupo_funcional_id": "G1", "grupo_funcional_label": "Água"},
        {"classe": "INHI", "grupo_funcional_id": "G2"},
    ]
    groups = [{"classe": "INEL", "grupo_funcional_id": key, "trecho": "água"} for key in ("G1", "G2")]
    incoming = parsed(kg.FunctionalGroupClassificationResult, {"groups": groups, "group": None})
    result = kg._merge_functional_group_results(incoming, allowed_groups=group_rows, top_k=1)
    assert result.model_dump() == kg._merge_functional_group_results(
        kg.FunctionalGroupClassificationResult(groups=groups), allowed_groups=group_rows, top_k=1,
    ).model_dump()
    assert [row["status"] for row in operations(result)] == ["corrected", "limited"]
    assert result.group.classe == "INHI"

    books = [{"caderno": "B1", "grupo_funcional_id": "G1", "classe": "INHI"}]
    items = [{"caderno": code, "trecho": "água"} for code in (" B1 ", "B1", "B2")]
    incoming = parsed(kg.CadernoClassificationResult, {"items": items})
    result = kg._filter_caderno_result_by_entries(incoming, allowed_entries=books)
    assert [row["status"] for row in operations(result)] == ["corrected", "deduplicated", "rejected"]
    assert result.items[0].grupo_funcional_id == "G1"

    options = [
        {"caderno": "B1", "componente": "TUBO", "grupo_funcional_id": "G1"},
        {"caderno": "B1", "componente": "CONEXÃO", "grupo_funcional_id": "G1"},
    ]
    choices = [{"caderno": "B1", "componente": part} for part in ("TORNEIRA", "TUBO", "CONEXÃO")]
    incoming = parsed(kg.ClassComponentResolutionResult, {"component_candidates": choices})
    result = kg._filter_component_result(incoming, options, 1)
    assert [row["status"] for row in operations(incoming)] == ["rejected", "corrected", "limited"]
    assert len(result) == 1 and result[0].grupo_funcional_id == "G1"


def test_attributes_distinguish_null_omission_duplicate_invalid_and_conflict():
    catalogue = [
        {"material": "PVC", "diametro": "20 MM", "acabamento": "LISO", "uso": "AGUA"},
        {"material": "COBRE", "diametro": "50 MM", "acabamento": "LISO", "uso": "AGUA"},
    ]
    raw_attributes = [
        {"name": "material", "value": "PVC"},
        {"name": "material", "value": "PVC"},
        {"name": "diametro", "value": "50 MM"},
        {"name": "acabamento", "value": None},
        {"name": "desconhecido"},
        {"name": "diâmetro", "value": "55 MM"},
    ]
    diagnostic = {
        "indicacoes": [{"atributo": "material", "valor": "PVC", "trecho": "tubo de PVC",
                       "origem": "servico_alvo", "normalizacao_considerada": None}],
        "caracteristicas_sem_par_admissivel": [{"caracteristica": "Isolamento", "trecho": "isolado",
                                              "origem": "contexto_documental", "motivo": "Sem atributo correspondente"}],
    }
    raw = parsed(kg.AttributeResolutionResult, {"attributes": raw_attributes}, diagnostic, attributes=True)
    kept = kg._validated_attributes(raw, catalogue)
    assert kept.model_dump() == kg._validated_attributes(
        kg.AttributeResolutionResult(attributes=raw_attributes), catalogue
    ).model_dump()
    assert kept.attributes == []
    record = audit_of(kept)
    assert record["attributes"]["omitted"] == ["uso"]
    assert [event["reason"] for event in operations(kept)] == [
        "combinacao_incompativel", "par_atributo_valor_duplicado", "combinacao_incompativel",
        "valor_nulo_explicito", "campo_valor_omitido", "par_atributo_valor_inadmissivel",
    ]
    assert record["diagnostic"] == diagnostic
    assert "isolado" not in kept.model_dump_json()

    distinct = kg.AttributeResolutionResult(attributes=[
        kg.ResolvedAttribute(name="material", value="PVC"),
        kg.ResolvedAttribute(name="material", value="COBRE"),
        kg.ResolvedAttribute(name="acabamento", value="LISO"),
    ])
    result = kg._validated_attributes(distinct, catalogue)
    assert [(x.name, x.value) for x in result.attributes] == [("acabamento", "LISO")]
    assert [op["reason"] for op in operations(result)] == [
        "valores_divergentes_para_o_atributo", "valores_divergentes_para_o_atributo", "admitido",
    ]


@pytest.mark.parametrize("mode", ["dense", "sparse", "hybrid"])
@pytest.mark.parametrize("choice", [[], [CHOICE], [{**CHOICE, "code": "XXX"}]])
def test_baselines_keep_functional_decision_and_preserve_diagnosis(tmp_path, monkeypatch, mode, choice):
    trace = kg.LocalTraceRecorder(trace_id="sample", trace_path=tmp_path/"trace.json")
    diagnosis = {**DIAGNOSTIC, "avaliacoes": [dict(DIAGNOSTIC["avaliacoes"][0], referencias=[["XXX"]])]}

    class Model:
        def with_structured_output(self, schema, *, include_raw):
            assert include_raw
            self.schema = schema
            return self

        def invoke(self, prompt, config):
            assert "REGISTRO DIAGNÓSTICO" in prompt and "Escolha somente candidatos presentes na lista." in prompt
            return {
                "raw": {"content": {"candidates": choice, "diagnostico": diagnosis}},
                "parsed": self.schema.model_validate({"candidates": choice, "diagnostico": diagnosis}),
                "parsing_error": None,
            }

    monkeypatch.setattr(baseline, "get_llm", lambda *a, **kw: Model())
    candidates = [{"code": "123", "description": "Tubo"}]
    row, = baseline.run_pipeline("tubo", retrieval_mode=mode, precomputed_candidates=candidates, trace_recorder=trace)
    old_style = baseline.BaselineRerankResult(candidates=choice)
    assert row["disambiguation"] == baseline._disambiguation_payload(baseline._selected_candidates(old_style, candidates))
    trace.write(status="success")
    step = json.loads(trace.trace_path.read_text())["steps"][-1]
    saved = row["decision_audit"]["llm_rerank"]
    assert step["step"] == "llm_rerank" and saved["execution_status"] == "completed"
    assert step["decision_audit"]["diagnostic"] == saved["diagnostic"] == diagnosis
    assert saved["diagnostic_issues"][0]["reason"] == "referencia_diagnostica_nao_oferecida"
    assert saved["functional_result"] == row["disambiguation"]


def test_costlink_final_admission_keeps_valid_code_and_never_uses_diagnostic_codes():
    raw = parsed(kg.DisambiguationResult, {"candidates": [dict(CHOICE, code=" 123 "), dict(CHOICE, code="456")]})
    coerced = kg._coerce_disambiguation_result(raw, disambiguation_top_k=1)
    service = kg.ServiceCandidate("123", "Descrição de catálogo", "B", "TUBO")
    product = kg.TextualProduct(product_text="Tubo", source_excerpt="Tubo")
    kwargs = dict(product=product, product_counter=1, sinapi_class_result=kg.SinapiClassClassificationResult(classes=[]),
                  functional_group_result=kg.FunctionalGroupClassificationResult(), caderno_result=kg.CadernoClassificationResult(items=[]),
                  component_resolution={}, component_branches=[], global_candidates=[service], candidate_branch_by_code={})
    row = kg._build_class_component_result_item(disambiguation_result=coerced, **kwargs)
    assert row["disambiguation"]["candidates"] == [dict(CHOICE, description=service.descricao)]
    assert row["decision_audit"]["global_disambiguation"]["selection"]["accepted"] == [("123",)]
    assert [op["status"] for op in operations(coerced)] == ["limited"]
    assert row["decision_audit"]["global_disambiguation"]["program_checks"][-1]["operations"][0]["status"] == "corrected"

    wrong = parsed(kg.DisambiguationResult, {"candidates": [dict(CHOICE, code="456")]})
    row = kg._build_class_component_result_item(disambiguation_result=wrong, **kwargs)
    assert row["disambiguation"]["candidates"] == []
    assert row["invalid_disambiguation_codes"] == ["456"]
    assert operations(wrong)[0]["reason"] == "codigo_nao_oferecido"


def test_costlink_stages_after_interruption_are_not_empty_model_responses(tmp_path):
    trace = kg.LocalTraceRecorder(trace_id="sample", trace_path=tmp_path/"trace.json")
    classes = parsed(kg.SinapiClassClassificationResult, {"classes": []})
    trace.record_step(step=KG_STAGES[0], prompt="tubo", metadata={}, output=classes.model_dump(), elapsed_seconds=0)
    row = kg._build_partial_class_component_result_item(
        product=kg.TextualProduct(product_text="tubo", source_excerpt="tubo"), product_counter=1,
        sinapi_class_result=classes, failure_stage="sinapi_class", trace_recorder=trace,
    )
    assert row["decision_audit"][KG_STAGES[0]]["diagnostic"] == DIAGNOSTIC
    for step in trace.steps[1:]:
        assert step["output"] is None and step["decision_audit"]["execution_status"] == "not_executed"
    assert row["disambiguation"] is None


@pytest.mark.parametrize("alias", ["gemini-3.1-flash-lite","gpt-5.4-nano","qwen3.8-flash","inkling-2-mini"])
def test_campaign_schema_and_transport_offline_preserve_inference_settings(tmp_path, monkeypatch, alias):
    executor = load_executor()
    monkeypatch.setattr(executor, "NEW_CAMPAIGN", True)
    register = json.loads(executor.REGISTER.read_text())
    settings, = (config for config in register["configuracao"]["modelos"].values()
                 if config["model_key"] == alias)
    budget = SimpleNamespace(reserve=lambda _: True, settle=lambda *args: None)

    received = []
    def wire(_transport, request):
        body = json.loads(request.content)
        received.append(body)
        content = {"candidates": [CHOICE], "diagnostico": DIAGNOSTIC}
        response = {
            "id": "gen-fixture", "object": "chat.completion", "created": 1, "model": settings["model"],
            "provider": "fixture", "choices": [{"index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": json.dumps(content), "reasoning": "auxiliar simulado"}}],
            "usage": {"prompt_tokens": 23, "completion_tokens": 12, "total_tokens": 35, "cost": 0},
        }
        return httpx.Response(200, json=response, request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", wire)
    # Cache locking is orthogonal to the already simulated HTTP transport.
    monkeypatch.setattr(executor.reference.CachedTransport, "handle_request", wire)
    class Transport(executor.Transport):
        model = settings

    folder = tmp_path/"http"
    extra_body = {"provider": {"require_parameters": True}, "reasoning": settings["reasoning"],
                  "max_tokens": settings["max_tokens"]}
    if "service_tier" in settings:
        extra_body["service_tier"] = settings["service_tier"]
    old_schema = closed_selection_schema(
        kg._disambiguation_result_model(1), kg.DisambiguationCandidate, code=["123"]
    )
    with httpx.Client(transport=Transport(folder, budget)) as client:
        llm = ChatOpenAI(model=settings["model"], api_key="fixture", base_url="https://fixture.invalid/api/v1",
                         temperature=0, extra_body=extra_body, http_client=client, max_retries=0)
        # Same response is processed through the actual previous and instrumented SDK schemas.
        old = llm.with_structured_output(old_schema).invoke("tubo")
        rec = kg.LocalTraceRecorder(trace_id="offline", trace_path=tmp_path/"rastro.json")
        result = kg._invoke_structured(structured_with_diagnostics(llm, old_schema), "tubo",
                                      config=None, step="global_disambiguation", trace_recorder=rec)
        assert result.model_dump(exclude={"diagnostico"}) == old.model_dump()
        assert len(received) == 2
        before, after = received
        assert {k: v for k, v in before.items() if k not in {"messages", "response_format"}} == {
            k: v for k, v in after.items() if k not in {"messages", "response_format"}}
        assert after["provider"] == settings["provider"]
        assert after.get("temperature") == settings.get("temperature")
        assert after.get("service_tier") == settings.get("service_tier")
        assert after["reasoning"] == settings["reasoning"] and after["max_tokens"] == settings["max_tokens"]
        schema = after["response_format"]["json_schema"]["schema"]
        assert Draft202012Validator(schema).is_valid({"candidates": [CHOICE], "diagnostico": DIAGNOSTIC})
        assert not Draft202012Validator(schema).is_valid({"candidates": [CHOICE, CHOICE], "diagnostico": DIAGNOSTIC})
        assert "diagnostico" in schema["properties"]
        audit = rec.steps[-1]["decision_audit"]
        receipt = json.loads(Path(audit["http_attempts"][0]["receipt"]).read_text())
        assert receipt["call_id"] == audit["call_id"]
        assert receipt["attempt_id"] == audit["http_attempts"][0]["attempt_id"]
        assert receipt["response_id"] == "gen-fixture"
        api = json.loads((folder/"0002-response.json").read_text())
        assert api["choices"][0]["message"]["reasoning"] == "auxiliar simulado"
        assert ACTIVE_CALL.get() is None


def test_reuse_checks_functional_fields_independently_of_missing_diagnostics():
    executor = load_executor()
    schema = diagnostic_schema(kg._disambiguation_result_model(1)).model_json_schema()
    schema["required"].append("diagnostico")
    body = {"response_format": {"json_schema": {"schema": schema}}}

    def completion(content):
        return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(content)}}]}

    assert executor.reusable_response(completion({"candidates": []}), body)
    assert executor.reusable_response(completion({"candidates": [], "diagnostico": 17}), body)
    assert not executor.reusable_response(completion({"candidates": [CHOICE, CHOICE]}), body)


@pytest.mark.parametrize("wire_records", [False, True])
def test_simulated_costlink_all_stages_shared_prefix_and_trace(tmp_path, monkeypatch, wire_records):
    rows = [{"classe": "INHI", "grupo_funcional_id": "G1", "grupo_funcional_label": "Água",
             "caderno": "B1", "componente": "TUBO"}]
    target = "Serviço-alvo: tubo de PVC\nContexto documental:\nrede de água com tubo de PVC"
    def rationale(identifiers):
        return {**DIAGNOSTIC, "avaliacoes": [dict(DIAGNOSTIC["avaliacoes"][0], referencias=[identifiers])]}

    responses = {
        "SinapiClassClassificationResult": {"classes": [{"codigo": "INHI", "trecho": "tubo"}],
                                           "diagnostico": rationale(["INHI"])},
        "FunctionalGroupClassificationResult": {
            "groups": [{"classe": "INHI", "grupo_funcional_id": "G1", "trecho": "tubo"}],
            "diagnostico": rationale(["INHI", "G1"]),
        },
        "CadernoClassificationResult": {"items": [{"caderno": "B1", "classe": "INHI",
                                                  "grupo_funcional_id": "G1", "trecho": "tubo"}],
                                        "diagnostico": rationale(["B1", "G1"])},
        "ClassComponentResolutionResult": {"component_candidates": [{
            "caderno": "B1", "componente": "TUBO", "grupo_funcional_id": "G1",
        }], "diagnostico": rationale(["B1", "TUBO", "G1"])},
        "AttributeResolutionResult": {
            "attributes": [{"name": "material", "value": "PVC"}],
            "diagnostico": {"indicacoes": [{"atributo": "material", "valor": "PVC", "trecho": "tubo de PVC",
                                           "origem": "servico_alvo", "normalizacao_considerada": None}],
                            "caracteristicas_sem_par_admissivel": []},
        },
        "DisambiguationResultTop1": {
            "candidates": [],
            "diagnostico": {"justificativa": "Não há evidência suficiente sobre a dimensão.",
                            "informacoes_ausentes": ["dimensão"], "avaliacoes": [dict(
                                DIAGNOSTIC["avaliacoes"][0], categoria="informacao_insuficiente",
                                motivo="A dimensão não consta na entrada."
                            )]},
        },
    }

    class Model:
        def with_structured_output(self, schema, *, include_raw):
            assert include_raw
            self.schema = schema
            return self

        def invoke(self, prompt, config):
            assert "REGISTRO DIAGNÓSTICO" in prompt
            raw = responses[self.schema.__name__]
            return {"raw": {"content": json.dumps(raw, ensure_ascii=False)},
                    "parsed": self.schema.model_validate(raw), "parsing_error": None}

    class Store:
        def list_sinapi_classes(self):
            return {"INHI": "Instalações hidrossanitárias"}

        require_sinapi_classes = list_sinapi_classes

        def component_entries_by_functional_group(self, group):
            return []

        def get_component_attribute_combinations(self, *args, **kwargs):
            return [{"material": "PVC", "diametro": "20 MM"}]

        def original_components_for_normalized(self, *args):
            return ["TUBO"]

        def search_services(self, **kwargs):
            return [kg.ServiceCandidate("123", "Tubo de PVC", "B1", "TUBO")]

    from contextlib import nullcontext
    from evaluation_kg.benchmark_artifacts import atomic_json, current_result

    model_key = "offline"
    client_scope = nullcontext()
    if wire_records:
        executor = load_executor()
        settings = json.loads(executor.REGISTER.read_text())["configuracao"]["modelos"]["qwen"]
        model_key = settings["model_key"]
        monkeypatch.setattr(executor, "NEW_CAMPAIGN", True)
        monkeypatch.setattr(executor, "CAMPAIGN_ID", "fixture-new-campaign")
        monkeypatch.setattr(executor, "WORK", tmp_path)
        receipts = tmp_path / "qwen" / "http" / "chain-kg-tubo"
        seen = []

        def wire(_transport, request):
            body = json.loads(request.content)
            assert "REGISTRO DIAGNÓSTICO" in json.dumps(body["messages"], ensure_ascii=False)
            name = body["response_format"]["json_schema"]["name"]
            seen.append(name)
            return httpx.Response(200, request=request, json={
                "id": f"gen-fixture-{len(seen)}", "object": "chat.completion", "created": 1,
                "model": settings["model"], "provider": "fixture",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {
                    "role": "assistant", "content": json.dumps(responses[name]),
                }}], "usage": {"prompt_tokens": 23, "completion_tokens": 12, "total_tokens": 35, "cost": 0},
            })

        monkeypatch.setattr(httpx.HTTPTransport, "handle_request", wire)
        transport = type("FixtureTransport", (executor.Transport,), {"model": settings})
        budget = SimpleNamespace(reserve=lambda _: True, settle=lambda *args: None)
        client_scope = httpx.Client(transport=transport(receipts, budget), trust_env=False)
        model = ChatOpenAI(model=settings["model"], api_key="fixture", temperature=0, http_client=client_scope,
                           max_retries=0, base_url="https://fixture.invalid/api/v1",
                           extra_body={"provider": {"require_parameters": True}, "reasoning": settings["reasoning"],
                                       "max_tokens": settings["max_tokens"]})
        monkeypatch.setattr(kg, "get_llm", lambda *args, **kwargs: model)
    else:
        monkeypatch.setattr(kg, "get_llm", lambda *args, **kwargs: Model())
    monkeypatch.setattr(kg, "GraphDBKGStore", lambda *args: Store())
    monkeypatch.setattr(kg, "_functional_groups_for_classes", lambda *a: rows)
    monkeypatch.setattr(kg, "_caderno_entries_for_functional_groups", lambda *a: rows)
    monkeypatch.setattr(kg, "_component_entries_for_functional_groups", lambda *a: rows)
    monkeypatch.setattr(kg, "_format_caderno_entries_with_scopes", lambda *a: "B1 | classe=INHI | grupo=G1")
    monkeypatch.setattr(kg, "_build_attribute_resolution_example", lambda **kwargs: "Exemplo sintético.")

    evidence_root = tmp_path / "retrieval-audit"
    kg_root = tmp_path / "qwen" / "chain-kg"
    recorders = {k: kg.LocalTraceRecorder(
        trace_id=f"fixture-{k}", trace_path=kg_root / "traces" / f"k{k}" / "tubo.json",
        metadata={"chunk_id": "tubo", "model_key": model_key, "limit_candidates": k},
        retrieval_root=evidence_root,
    ) for k in (5, 15)}
    with client_scope:
        output = kg.run_pipeline_variants_with_usage(
            target, model_key=model_key, limit_candidates_values=[5, 15], trace_recorders_by_limit=recorders,
        )
    event_ids = []
    for k, trace in recorders.items():
        entry, = output[k]["pipeline_result"]
        calls = [step for step in trace.steps if step["step"] in KG_STAGES]
        assert tuple(step["step"] for step in calls) == KG_STAGES
        assert all(step["decision_audit"]["diagnostic_status"] == "complete" for step in calls)
        assert calls[-1]["output"]["candidates"] == [] and entry["disambiguation"]["candidates"] == []
        assert entry["decision_audit"]["attribute_resolution"][0]["attributes"]["omitted"] == ["diametro"]
        assert entry["decision_audit"]["attribute_resolution"][0]["retrieval_attributes_after"] == {"material": "PVC"}
        assert entry["decision_audit"]["global_disambiguation"]["diagnostic"]["informacoes_ausentes"] == ["dimensão"]
        assert trace.steps[-2]["step"] == "candidate_retrieval_checks"
        event_ids.append([step["decision_audit"]["call_id"] for step in calls])
        trace.write(status="success")
        (tmp_path/f"result-k{k}.json").write_text(json.dumps(entry, ensure_ascii=False, indent=2))
        if wire_records:
            condition = dict(campaign_id="fixture-new-campaign", model_slug="qwen", model_key=model_key,
                             method="chain-kg", k=k)
            path = kg_root / "results" / f"k{k}" / "tubo.json"
            result = dict(chunk_id="tubo", condition=condition, model_key=model_key, limit_candidates=k,
                          status="success", experiment_fingerprint="fixture", gold_items=[], pipeline_result=[entry],
                          trace=trace.result_ref() | {
                              "campaign_relative_path": trace.trace_path.relative_to(tmp_path).as_posix(),
                          })
            atomic_json(path, result)
            assert current_result(path, "tubo", dict(condition=condition, fingerprint="fixture", gold_items=[]))
    if wire_records:
        assert len(seen) == 7
    assert event_ids[0][:-1] == event_ids[1][:-1]
    assert event_ids[0][-1] != event_ids[1][-1]
