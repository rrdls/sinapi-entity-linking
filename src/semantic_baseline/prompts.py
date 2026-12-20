"""Prompts for the semantic baseline."""

from __future__ import annotations

from disambiguation_prompt_common import (  # noqa: E402
    DISAMBIGUATION_COMPATIBILITY_CHECKS,
    DISAMBIGUATION_RESPONSE_INSTRUCTIONS,
    format_disambiguation_rules,
)


RERANK_PROMPT_TEMPLATE = """Você é um assistente técnico de construção civil.

Tarefa: escolher no máximo {disambiguation_top_k} serviço(s) SINAPI compatível(is) com o texto do chunk, usando apenas os candidatos recuperados por similaridade textual/semântica.

Texto do chunk:
{chunk_text}

Candidatos recuperados:
{candidates}

REGRAS
{rules}

Conferência de compatibilidade:
{compatibility_checks}

{response_instructions}
"""


def format_rerank_prompt(
    *,
    chunk_text: str,
    candidates: str,
    disambiguation_top_k: int = 1,
) -> str:
    return RERANK_PROMPT_TEMPLATE.format(
        compatibility_checks=DISAMBIGUATION_COMPATIBILITY_CHECKS,
        response_instructions=DISAMBIGUATION_RESPONSE_INSTRUCTIONS,
        rules=format_disambiguation_rules(disambiguation_top_k),
        disambiguation_top_k=max(1, int(disambiguation_top_k)),
        chunk_text=chunk_text,
        candidates=candidates,
    )


RERANK_PROMPT = format_rerank_prompt(
    chunk_text="{chunk_text}",
    candidates="{candidates}",
    disambiguation_top_k=1,
)
