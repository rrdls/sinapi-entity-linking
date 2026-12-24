"""Shared prompt pieces for SINAPI service disambiguation."""

from __future__ import annotations

import json
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from typing import Any, Mapping


_SERVICE_INPUT = ContextVar("curated_service_input", default=None)
_SERVICE_TARGET_PREFIX = "Serviço-alvo: "
_DOCUMENTARY_CONTEXT_HEADER = "\nContexto documental:"
_SERVICE_FOCUS_RULE = """ESCOPO DA UNIDADE CURADA (aplicável a esta chamada)
Interprete somente o Serviço-alvo identificado na entrada.
Use o Contexto documental para recuperar características e condições que se aplicam a esse alvo, sem transferir atributos de outros serviços.
Quando as regras da etapa se referirem ao texto do chunk ou aos seus itens, aplique-as a esse alvo com seu contexto, não aos outros serviços mencionados.
Não classifique, extraia atributos ou selecione códigos para outros serviços do contexto.
"""


@contextmanager
def focused_service_input(text: str):
    """Opt in for one curated unit; never infer a target or read gold."""
    text = text.strip()
    separator = _DOCUMENTARY_CONTEXT_HEADER + "\n"
    if not text.startswith(_SERVICE_TARGET_PREFIX) or separator not in text:
        raise ValueError("Expected explicit service target and documentary context")
    target, context = text[len(_SERVICE_TARGET_PREFIX):].split(separator, 1)
    if not target.strip() or not context.strip() or target not in context:
        raise ValueError("Target must be a nonempty literal part of context")
    token = _SERVICE_INPUT.set(text)
    try:
        yield
    finally:
        _SERVICE_INPUT.reset(token)


def service_input_context(text: str):
    """Apply context-specific instructions only when documentary context is present."""
    if text.strip().startswith(_SERVICE_TARGET_PREFIX) and _DOCUMENTARY_CONTEXT_HEADER in text:
        return focused_service_input(text)
    return nullcontext()


def apply_service_focus(prompt: str) -> str:
    text = _SERVICE_INPUT.get()
    if text is None:
        return prompt
    if text not in prompt:
        raise ValueError("Active stage lost the complete curated service input")
    return _SERVICE_FOCUS_RULE + "\n" + prompt


DISAMBIGUATION_RESPONSE_INSTRUCTIONS = """Responda em JSON válido, obedecendo ao schema estruturado solicitado.
Cada item em candidates deve conter obrigatoriamente os campos code, description e justification.
Não omita justification.
Retorne somente o objeto JSON final.
Não escreva raciocínio, análise, markdown, comentários ou texto fora do JSON.
Cada justification deve ter no máximo 2 frases curtas."""


DISAMBIGUATION_COMPATIBILITY_CHECKS = """- O limite de candidatos é um teto, não uma meta: não complete a lista com serviços apenas parecidos.
- Confira o objeto e a ação executiva prescritos antes de comparar material e dimensões. Um material presente como subitem não torna outro serviço equivalente. Não troque assentamento por moldagem, nem execução do item por tratamento de um detalhe não solicitado.
- Rejeite cada contradição explícita, mesmo quando o candidato tiver score alto ou pertencer à mesma família. Retorne somente os candidatos que passam por essa conferência.
- Ausência de uma característica no mapa de atributos não é, sozinha, contradição. Confira também descrição e subitens; não exija que todos os campos repitam a mesma característica. Informação desconhecida continua desconhecida: não a invente na justificativa nem a apresente como comprovação positiva."""


DISAMBIGUATION_RULES_TEMPLATE = """1. O texto do chunk é o alvo da decisão.
2. Não invente serviço, código, caderno, componente, classe ou grupo funcional.
3. Escolha somente candidatos presentes na lista.
4. Priorize candidatos cuja descrição seja compatível com o item descrito no chunk.
5. Use metadados disponíveis do candidato como evidência auxiliar, incluindo caderno, componente, classe, grupo funcional, atributos e subitens da composição.
6. Priorize candidatos que cubram atributos explícitos do texto sem contradição objetiva.
7. Use os subitens da composição como evidência auxiliar; eles podem confirmar ou contradizer o insumo principal.
8. Não escolha candidato que contradiga dimensão, material, aplicação, função ou atributo explícito do texto.
9. Não escolha serviço para item sem evidência no texto.
10. Se nenhum candidato for tecnicamente compatível, retorne candidates=[].
11. Retorne no máximo {disambiguation_top_k} candidato(s), ordenados do mais compatível para o menos compatível.
12. Se houver múltiplos candidatos tecnicamente aceitáveis, escolha os mais diretamente sustentados pelo texto e pelas evidências disponíveis.
13. Copie code e description exatamente dos candidatos fornecidos.
14. Retorne os campos como code, description e justification."""


def format_disambiguation_rules(disambiguation_top_k: int = 1) -> str:
    top_k = max(1, int(disambiguation_top_k))
    return DISAMBIGUATION_RULES_TEMPLATE.format(disambiguation_top_k=top_k)


COMMON_DISAMBIGUATION_RULES = format_disambiguation_rules(1)


def _get(candidate: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        value = candidate.get(key)
        if value is not None:
            return value
    return None


def format_disambiguation_candidate(
    candidate: Mapping[str, Any],
    *,
    rank: int | None = None,
) -> str:
    """Format one candidate with the common fields used by both pipelines."""
    payload = {
        "rank": rank if rank is not None else _get(candidate, "rank"),
        "code": _get(candidate, "code", "codigo_sinapi"),
        "description": _get(candidate, "description", "descricao"),
        "classe_sinapi": _get(candidate, "classe_sinapi", "classe_sinapi_primary"),
        "grupo_funcional_id": _get(candidate, "grupo_funcional_id"),
        "grupo_funcional_label": _get(candidate, "grupo_funcional_label"),
        "caderno": _get(candidate, "caderno"),
        "componente": _get(candidate, "componente"),
        "normalized_component": _get(candidate, "normalized_component"),
        "score": _get(candidate, "score"),
        "attributes": _get(candidate, "attributes") or {},
        "matched_attributes": _get(candidate, "matched_attributes") or {},
        "composition_items": _get(candidate, "composition_items") or [],
    }
    return json.dumps(payload, ensure_ascii=False)


def format_disambiguation_candidates(candidates: list[Mapping[str, Any]]) -> str:
    return "\n".join(
        format_disambiguation_candidate(candidate, rank=index)
        for index, candidate in enumerate(candidates, 1)
    )
