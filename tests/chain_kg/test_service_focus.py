import sys

import pytest
from chain_kg import pipeline as chain
from semantic_baseline import pipeline as baseline
from src.chain_kg.pipeline import _invoke_structured
from disambiguation_prompt_common import (
    DISAMBIGUATION_COMPATIBILITY_CHECKS,
    DISAMBIGUATION_RESPONSE_INSTRUCTIONS,
    focused_service_input,
    format_disambiguation_rules,
    service_input_context,
)

TEXT = "Serviço-alvo: tubos\nContexto documental:\nUsar tubos e portas."


class Model:
    def __init__(self): self.prompts = []
    def invoke(self, prompt, config=None):
        self.prompts.append(prompt)
        return {"ok": True}


class Trace:
    def __init__(self): self.steps = []
    def record_step(self, **kw): self.steps.append(kw)


def call(model, prompt, step="stage", trace=None):
    return _invoke_structured(model, prompt, config=None, step=step, trace_recorder=trace)


def test_legacy_exact():
    model = Model()
    call(model, TEXT)
    assert model.prompts == [TEXT]


@pytest.mark.parametrize("step", ["classification_sinapi_class", "classification_functional_group",
    "classification_caderno", "component", "attributes", "disambiguation", "llm_rerank"])
def test_focus_common_for_each_stage_and_trace(step):
    model, trace = Model(), Trace()
    prompt = "Tarefa nativa\n" + TEXT + "\nCandidatos: A,B"
    with focused_service_input(TEXT):
        assert call(model, prompt, step, trace) == {"ok": True}
    sent = model.prompts[0]
    assert TEXT in sent and "Candidatos: A,B" in sent
    assert "Interprete somente o Serviço-alvo" in sent
    assert trace.steps[0]["prompt"] == sent


def test_missing_context_blocked_before_call():
    model = Model()
    with focused_service_input(TEXT):
        with pytest.raises(ValueError): call(model, "Somente tubos")
    assert model.prompts == []


def test_reset_after_error_and_nested_context():
    model = Model()
    other = "Serviço-alvo: portas\nContexto documental:\nUsar tubos e portas."
    with focused_service_input(TEXT):
        with pytest.raises(RuntimeError):
            with focused_service_input(other): raise RuntimeError("test")
        call(model, TEXT)
    call(model, "legacy")
    assert "Interprete somente o Serviço-alvo" in model.prompts[0]
    assert model.prompts[1] == "legacy"


@pytest.mark.parametrize("text", ["plain", "Serviço-alvo: \nContexto documental:\nx",
    "Serviço-alvo: tubos\nContexto documental:\nportas"])
def test_invalid_or_nonliteral_unit(text):
    with pytest.raises(ValueError):
        with focused_service_input(text): pass


def test_declared_context_cannot_be_empty():
    with pytest.raises(ValueError):
        with service_input_context("Serviço-alvo: tubos\nContexto documental:"):
            pytest.fail("An empty context must be rejected")


def test_outer_error_does_not_leak():
    with pytest.raises(RuntimeError):
        with focused_service_input(TEXT): raise RuntimeError("test")
    model = Model()
    call(model, "legacy after error")
    assert model.prompts == ["legacy after error"]


@pytest.mark.parametrize("top_k", [1, 3])
def test_native_final_prompts_share_decision_rules_and_block_order(monkeypatch, top_k):
    prompts = []

    class StubModel:
        def with_structured_output(self, schema, *, include_raw):
            assert include_raw
            self.schema = schema
            return self

        def invoke(self, prompt, config=None):
            prompts.append(prompt)
            return {"parsed": self.schema(candidates=[]), "raw": None, "parsing_error": None}

    monkeypatch.setattr(chain, "get_llm", lambda *args, **kwargs: StubModel())
    monkeypatch.setattr(baseline, "get_llm", lambda *args, **kwargs: StubModel())
    candidate = chain.ServiceCandidate("12345", "Tubo de PVC", "Caderno de tubos", "TUBO")
    with focused_service_input(TEXT):
        chain.disambiguate_global_kg(
            product=chain.TextualProduct(product_text=TEXT, source_excerpt=TEXT),
            caderno_branches=[{"caderno": candidate.caderno}],
            candidates=[candidate],
            model_key="offline",
            disambiguation_top_k=top_k,
        )
    baseline.run_pipeline(
        TEXT,
        model_key="offline",
        disambiguation_top_k=top_k,
        precomputed_candidates=[candidate.model_dump()],
    )

    chain_prompt, baseline_prompt = prompts
    for prompt in prompts:
        blocks = [
            "Tarefa:", TEXT, '"code": "12345"', format_disambiguation_rules(top_k),
            DISAMBIGUATION_COMPATIBILITY_CHECKS, DISAMBIGUATION_RESPONSE_INSTRUCTIONS,
        ]
        positions = [prompt.index(block) for block in blocks]
        assert positions == sorted(positions)
        assert "Interprete somente o Serviço-alvo" in prompt
    assert "Branches analisadas:" in chain_prompt
    assert "Branches analisadas:" not in baseline_prompt


@pytest.mark.parametrize("module,entry", [
    (chain, "run_pipeline"),
    (chain, "run_pipeline_with_usage"),
    (chain, "run_pipeline_variants_with_usage"),
    (chain, "main"),
    (baseline, "run_pipeline"),
    (baseline, "run_pipeline_with_usage"),
    (baseline, "main"),
])
def test_public_entrypoints_focus_curated_input_and_preserve_single_field_inputs(monkeypatch, module, entry):
    prompts = []

    class StubModel:
        def with_structured_output(self, schema, *, include_raw):
            assert include_raw
            self.schema = schema
            return self

        def invoke(self, prompt, config=None):
            prompts.append(prompt)
            parsed = self.schema(classes=[]) if module == chain else self.schema(candidates=[])
            return {"parsed": parsed, "raw": None, "parsing_error": None}

    class Store:
        def list_sinapi_classes(self):
            return {"INHI": "Instalações hidrossanitárias"}

        require_sinapi_classes = list_sinapi_classes

        def component_entries_by_functional_group(self, group):
            return []

    monkeypatch.setattr(module, "get_llm", lambda *args, **kwargs: StubModel())
    if module == chain:
        monkeypatch.setattr(chain, "GraphDBKGStore", lambda *args, **kwargs: Store())
    else:
        monkeypatch.setattr(
            baseline, "retrieve_candidates", lambda *args, **kwargs: [{"code": "A", "description": "Tubo"}]
        )
    args = {"limit_candidates_values": [5, 10]} if entry == "run_pipeline_variants_with_usage" else {}

    target_only = "Serviço-alvo: tubos\ncom juntas soldáveis"
    for text in (TEXT, "Usar tubos", target_only):
        fn = getattr(module, entry)
        if entry == "main":
            monkeypatch.setattr(sys, "argv", [module.__file__, text])
            fn()
        else:
            fn(text, **args)

    curated, plain, single_field = prompts
    assert TEXT in curated and "Interprete somente o Serviço-alvo" in curated
    assert "Usar tubos" in plain and "Interprete somente o Serviço-alvo" not in plain
    assert target_only in single_field and "Contexto documental" not in single_field
