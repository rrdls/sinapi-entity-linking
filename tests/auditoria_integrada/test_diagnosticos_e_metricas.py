"""Isolated probes of diagnostic flags and independent arithmetic for the audit."""

import importlib.util
from pathlib import Path

import pytest

from chain_kg.pipeline import DisambiguationResult
from decision_audit import ValidationAudit, capture_parsed, diagnostic_schema, diagnostic_prompt

ROOT = Path(__file__).resolve().parents[2]


def diagnostic_ref():
    return {"justificativa": "A alternativa corresponde ao objeto", "informacoes_ausentes": [],
            "avaliacoes": [{"referencias": [["123"]], "categoria": "menos_diretamente_sustentada",
                            "motivo": "Motivo sintético.", "evidencias": ["Trecho sintético"]}]}


@pytest.mark.parametrize(("kind", "expected"), [
    ("ausente", "diagnostico_ausente"),
    ("incompleto", "missing"),
    ("invalido", "model_type"),
    ("fora_da_lista", "referencia_diagnostica_nao_oferecida"),
    ("justificativa_vazia", "justificativa_geral_ausente"),
    ("avaliacao_sem_substancia", None),
])
def test_diagnostico_independente_da_validade_funcional(kind, expected):
    diagnostic = diagnostic_ref()
    if kind == "ausente":
        diagnostic = None
    if kind == "incompleto":
        diagnostic.pop("informacoes_ausentes")
    if kind == "invalido":
        diagnostic = 42
    if kind == "fora_da_lista":
        diagnostic["avaliacoes"][0]["referencias"] = [["outside"]]
    if kind == "justificativa_vazia":
        diagnostic["justificativa"] = " "
    if kind == "avaliacao_sem_substancia":
        diagnostic["avaliacoes"][0].update(motivo=" ", evidencias=[])
    selected = {"code": "123", "description": "Peça de teste", "justification": "A mais adequada"}
    schema = diagnostic_schema(DisambiguationResult)
    parsed = schema.model_validate({"candidates": [selected], "diagnostico": diagnostic})
    capture_parsed({"execution_status": "completed"}, parsed, None, attributes=False)
    audit = ValidationAudit("teste", parsed)
    functional = DisambiguationResult(candidates=[selected])
    audit.finish(functional, offered=[{"code": "123"}], indicated=[selected],
                 accepted=functional.candidates, fields=("code",))
    reasons = {item["reason"] for item in audit.record["diagnostic_issues"]}
    assert functional.candidates[0].code == "123" and audit.record["functional_status"] == "accepted"
    assert reasons == ({expected} if expected is not None else set())
    assert audit.record["diagnostic_status"] == ("incomplete_or_inconsistent" if expected else "complete")


def test_prompt_diagnostico_preserva_regra_de_selecao_e_ordem_dos_identificadores():
    original = "Selecione uma alternativa admissível ou devolva uma lista vazia."
    prompt = diagnostic_prompt(original, ("caderno", "componente", "grupo_funcional_id"))
    assert prompt.startswith(original + "\n\nREGISTRO DIAGNÓSTICO\n")
    assert "até duas frases" in prompt and "caderno, componente, grupo_funcional_id" in prompt
    assert "sem expor raciocínio interno detalhado" in prompt
    attr = diagnostic_prompt("Extraia os atributos pertinentes.", (), attributes=True)
    assert "serviço-alvo ou do contexto documental" in attr and "normalização" in attr


def load_aggregation():
    spec = importlib.util.spec_from_file_location("new_assessment_aggregation", ROOT / "scripts/apurar_nova_campanha.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_record(selected, candidates, *, status="success", with_tokens=True):
    totals = {"input_tokens": 30, "output_tokens": 5, "reasoning_tokens": 3, "total_tokens": 35}
    return {"status": status, "pipeline_result": [{
        "candidates": [{"code": code} for code in candidates],
        "disambiguation": {"candidates": [{"code": selected}] if selected else []},
    }], "token_usage": {"calls": [{"has_usage": with_tokens, "step": "llm_rerank", **totals}] if candidates else [],
                        "totals": totals if candidates and with_tokens else None,
                        "call_count": int(bool(candidates)), "calls_with_usage": int(bool(candidates) and with_tokens)}}


def calculate(record):
    module = load_aggregation()
    return module.individual(record, {"k": 5}, record["pipeline_result"][0], {"A"})


def test_denominadores_de_acerto_e_disponibilidade_sobre_cinco_servicos():
    module = load_aggregation()
    rows = [calculate(make_record(chosen, codes)) for chosen, codes in (
        ("A", ["A", "B"]), ("B", ["B", "A"]), (None, ["A"]), ("B", ["B"]), (None, []),
    )]
    measured = module.outcome_summary(rows)
    assert measured["hit_1"] == 1 / 5
    assert measured["candidate_recall"] == 3 / 5
    assert measured["acerto_condicionado"] == 1 / 3
    assert measured["precisao_validas"] == 1 / 3
    assert (measured["insucessos_com_aceitavel"], measured["insucessos_sem_aceitavel"]) == (2, 2)
    assert [row["reason_empty"] for row in rows] == [None, None, "selecao_vazia", None, "sem_candidatos"]


def test_falha_tecnica_e_codigo_inadmissivel_nao_viram_abstencao():
    with pytest.raises(ValueError, match="Decisão"):
        calculate(make_record(None, ["A"], status="error"))
    with pytest.raises(ValueError, match="Decisão"):
        calculate(make_record("B", ["A"]))


def test_consumo_medio_inclui_zero_estrutural_e_falta_de_telemetria():
    module = load_aggregation()
    rows = [calculate(make_record("A", ["A"])),
            calculate(make_record(None, [])),
            calculate(make_record("B", ["B"], with_tokens=False))]
    measured = module.consumption(rows)
    assert measured["n_com_consumo"] == 1
    assert measured["chamadas_atribuidas"] == 2 and measured["chamadas_com_uso"] == 1
    assert measured["chamadas_media"] == 1
    assert measured["chamadas_media_por_servico_planejado"] == 2 / 3
    assert measured["n_sem_chamada"] == measured["n_sem_telemetria_com_chamada"] == 1
    assert measured["total_tokens_media"] == 35
    assert measured["total_tokens_total"] == 35
    assert measured["total_tokens_total_cobertura_integral"] is None
    assert measured["total_tokens_soma_observada"] == 35
    assert measured["total_tokens_cobertura"] == 1 / 2


def test_transicao_com_troca_de_saida_e_conjunto_igual():
    module = load_aggregation()
    a = {"s": calculate(make_record("A", ["A", "B"])), "t": calculate(make_record(None, []))}
    b = {"s": calculate(make_record(None, ["B", "A"])), "t": calculate(make_record("A", ["A"]))}
    result = module.transitions(a, b, list(a))
    assert (result["ganho_acerto"], result["perda_acerto"]) == (1, 1)
    assert (result["ganho_disponibilidade"], result["perda_disponibilidade"]) == (1, 0)
    assert result["perda_com_disponibilidade_nos_dois"] == 1
    assert result["perda_lista_igual"] == 0


def test_telemetria_parcial_nao_imputa_zero_para_raciocinio():
    from evaluation_kg.campaign_consumption import reported_tokens

    module = load_aggregation()
    record = make_record("A", ["A"])
    values = reported_tokens({"prompt_tokens": 30, "completion_tokens": 5})
    row = module.individual(record, {"k": 5}, record["pipeline_result"][0], {"A"}, [("llm_rerank", values)])
    measured = module.consumption([row])
    assert measured["chamadas_com_uso_parcial"] == 1
    assert measured["total_tokens_total"] == 35
    assert measured["reasoning_tokens_total"] == 0 and measured["reasoning_tokens_cobertura"] == 0
    assert measured["reasoning_tokens_total_cobertura_integral"] is None


def test_piloto_contabiliza_diagnostico_invalido_sem_desconsiderar_decisao(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    from validar_piloto import diagnostic_indicators

    measurements = diagnostic_indicators({
        "diagnostic": {"justificativa": ["inválido"], "avaliacoes": [{
            "referencias": 42, "motivo": "tubo", "evidencias": ["tubo", "trecho ausente"],
        }]},
        "diagnostic_issues": [{"reason": "list_type"}],
        "selection": {"offered": [["123"]], "without_individual_assessment": [["123"]]},
    }, "Serviço-alvo: tubo")
    assert measurements["eligible"] == measurements["present"] == 1
    assert measurements["formally_valid"] == measurements["general_reason_nonempty"] == 0
    assert measurements["localized_evidence"] == 1 and measurements["textual_evidence"] == 2
    assert measurements["references_declared"] == 0
