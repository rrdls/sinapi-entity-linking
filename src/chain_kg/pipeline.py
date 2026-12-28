"""Pipeline KG: texto do chunk → classe SINAPI → grupo funcional → caderno → componente → atributos → busca RDF → desambiguação."""

from __future__ import annotations

import argparse
import copy
import json
from os.path import relpath
import re
import sys
import time
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path
from typing import Any, Optional, Protocol
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.models import get_llm, list_models  # noqa: E402
from decision_audit import (
    ACTIVE_CALL,
    KG_STAGES,
    AuditableResult,
    ValidationAudit,
    audit_of,
    capture_parsed,
    diagnostic_prompt,
    structured_with_diagnostics,
    result_audit,
    skipped,
)
from src.retrieval_audit import ACTIVE as RETRIEVAL_AUDIT, audit_scope, retrieval_run, retrieval_stage
from selection_schema import closed_selection_schema  # noqa: E402
from chain_kg.graphdb_store import (  # noqa: E402
    DEFAULT_CHAIN_KG_QUERY_ENDPOINT, DEFAULT_GRAPHDB_QUERY_ENDPOINT,
    GraphDBKGStore, GraphDBPreflightError,
)
from chain_kg.kg_store import DEFAULT_KG_PATH, KGStore, ServiceCandidate  # noqa: E402
from chain_kg.iri import slugify  # noqa: E402
from chain_kg.catalog_dimensions import (  # noqa: E402
    cable_section_matches,
    catalogue_diameter,
    explicit_target_inches,
)
from chain_kg.group_context import composition_evidence, exclusive_group_subitems  # noqa: E402
from evaluation_kg.benchmark_artifacts import atomic_json  # noqa: E402
from disambiguation_prompt_common import (  # noqa: E402
    DISAMBIGUATION_COMPATIBILITY_CHECKS,
    DISAMBIGUATION_RESPONSE_INSTRUCTIONS,
    format_disambiguation_rules,
    format_disambiguation_candidates,
    apply_service_focus,
    service_input_context,
)


class KGStoreProtocol(Protocol):
    def classification_context(self) -> str: ...

    def list_sinapi_classes(self) -> dict[str, str]: ...

    def classification_context_by_sinapi_class(self, classe_codigo: str) -> str: ...

    def component_entries_by_sinapi_class(self, classe_codigo: str) -> list[dict[str, str]]: ...

    def component_entries_by_functional_group(self, grupo_funcional_id: str | None) -> list[dict[str, str]]: ...

    def list_functional_groups(self, classe_codigo: str | None = None) -> list[dict[str, Any]]: ...

    def list_cadernos_by_sinapi_class(self, classe_codigo: str) -> list[str]: ...

    def list_cadernos(self) -> list[str]: ...

    def get_caderno_scope(self, caderno: str) -> str: ...

    def list_components(self, caderno: str) -> list[str]: ...

    def original_components_for_normalized(self, caderno: str, componente: str) -> list[str]: ...

    def get_component_attributes(self, caderno: str, componente: str) -> dict[str, list[str]]: ...

    def get_component_attribute_combinations(
        self,
        caderno: str,
        componente: str,
        *,
        functional_group_id: str | None = None,
    ) -> list[dict[str, str]]: ...

    def search_services(
        self,
        *,
        caderno: str,
        componente: str,
        attributes: dict[str, Any],
        limit: int | None = 20,
        functional_group_id: str | None = None,
    ) -> list[ServiceCandidate]: ...


def _capture_retrieval_queries(kg_store: KGStoreProtocol) -> AbstractContextManager[list[str]]:
    capture = getattr(kg_store, "capture_sparql_queries", None)
    return capture() if callable(capture) else nullcontext([])


def _get_nested(data: Any, path: list[str]) -> Any:
    current = data
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _first_number(*values: Any) -> int | None:
    for value in values:
        if value is None:
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def _extract_usage_from_dict(data: dict[str, Any] | None) -> dict[str, int] | None:
    if not data:
        return None

    token_usage = data.get("token_usage") if isinstance(data.get("token_usage"), dict) else data
    completion_details = token_usage.get("completion_tokens_details") or {}
    output_details = token_usage.get("output_token_details") or {}

    input_tokens = _first_number(
        token_usage.get("input_tokens"),
        token_usage.get("prompt_tokens"),
    )
    output_tokens = _first_number(
        token_usage.get("output_tokens"),
        token_usage.get("completion_tokens"),
    )
    total_tokens = _first_number(token_usage.get("total_tokens"))
    reasoning_tokens = _first_number(
        token_usage.get("reasoning_tokens"),
        completion_details.get("reasoning_tokens"),
        output_details.get("reasoning"),
        output_details.get("reasoning_tokens"),
        _get_nested(token_usage, ["completion_tokens_details", "reasoning_tokens"]),
        _get_nested(token_usage, ["output_token_details", "reasoning"]),
    )

    if input_tokens is None and output_tokens is None and total_tokens is None and reasoning_tokens is None:
        return None

    input_tokens = input_tokens or 0
    output_tokens = output_tokens or 0
    reasoning_tokens = reasoning_tokens or 0
    total_tokens = total_tokens if total_tokens is not None else input_tokens + output_tokens
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "reasoning_tokens": reasoning_tokens,
        "total_tokens": total_tokens,
    }


def _extract_usage_from_llm_result(response: LLMResult) -> tuple[dict[str, int] | None, str | None]:
    llm_output = response.llm_output or {}
    model_name = llm_output.get("model_name")

    usage = _extract_usage_from_dict(llm_output)
    if usage:
        return usage, model_name

    for generation_group in response.generations:
        for generation in generation_group:
            message = getattr(generation, "message", None)
            if message is None:
                continue
            usage_metadata = getattr(message, "usage_metadata", None)
            usage = _extract_usage_from_dict(usage_metadata)
            if usage:
                metadata_model = getattr(message, "response_metadata", {}).get("model_name")
                return usage, model_name or metadata_model
            response_metadata = getattr(message, "response_metadata", None)
            usage = _extract_usage_from_dict(response_metadata)
            if usage:
                metadata_model = response_metadata.get("model_name") if response_metadata else None
                return usage, model_name or metadata_model

    return None, model_name


class TokenUsageCollector:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def callback_for_step(
        self,
        *,
        step: str,
        model_key: str,
        metadata: dict[str, Any] | None = None,
    ) -> BaseCallbackHandler:
        return _TokenUsageCallback(
            collector=self,
            step=step,
            model_key=model_key,
            metadata=metadata or {},
        )

    def add_call(
        self,
        *,
        step: str,
        model_key: str,
        model_name: str | None,
        usage: dict[str, int] | None,
        metadata: dict[str, Any],
    ) -> None:
        self.calls.append(
            {
                "step": step,
                "model_key": model_key,
                "model_name": model_name,
                "has_usage": usage is not None,
                "input_tokens": usage.get("input_tokens", 0) if usage else 0,
                "output_tokens": usage.get("output_tokens", 0) if usage else 0,
                "reasoning_tokens": usage.get("reasoning_tokens", 0) if usage else 0,
                "total_tokens": usage.get("total_tokens", 0) if usage else 0,
                "metadata": {key: str(value) for key, value in metadata.items()},
            }
        )

    def to_dict(self) -> dict[str, Any]:
        calls_with_usage = [call for call in self.calls if call["has_usage"]]
        totals = None
        if calls_with_usage:
            totals = {
                "input_tokens": sum(call["input_tokens"] for call in calls_with_usage),
                "output_tokens": sum(call["output_tokens"] for call in calls_with_usage),
                "reasoning_tokens": sum(call["reasoning_tokens"] for call in calls_with_usage),
                "total_tokens": sum(call["total_tokens"] for call in calls_with_usage),
            }
        return {
            "totals": totals,
            "calls": self.calls,
            "call_count": len(self.calls),
            "calls_with_usage": len(calls_with_usage),
        }


def _clone_token_usage_collector(
    collector: TokenUsageCollector,
) -> TokenUsageCollector:
    clone = TokenUsageCollector()
    clone.calls = copy.deepcopy(collector.calls)
    return clone


class _TokenUsageCallback(BaseCallbackHandler):
    def __init__(
        self,
        *,
        collector: TokenUsageCollector,
        step: str,
        model_key: str,
        metadata: dict[str, Any],
    ) -> None:
        self.collector = collector
        self.step = step
        self.model_key = model_key
        self.metadata = metadata

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        usage, model_name = _extract_usage_from_llm_result(response)
        self.collector.add_call(
            step=self.step,
            model_key=self.model_key,
            model_name=model_name,
            usage=usage,
            metadata=self.metadata,
        )


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


class LocalTraceRecorder:
    def __init__(
        self,
        *,
        trace_id: str,
        trace_path: str | Path,
        metadata: dict[str, Any] | None = None,
        retrieval_root: Path | None = None,
    ) -> None:
        self.trace_id = trace_id
        self.trace_path = Path(trace_path)
        self.retrieval_root = retrieval_root or self.trace_path.parent / "retrieval-audit"
        self.retrieval_evidence: dict[str, Any] | None = None
        self.metadata = metadata or {}
        self.steps: list[dict[str, Any]] = []
        self._sha256: str | None = None

    def record_step(
        self,
        *,
        step: str,
        prompt: str,
        metadata: dict[str, Any],
        output: Any = None,
        error: str | None = None,
        elapsed_seconds: float,
        token_usage_calls: list[dict[str, Any]] | None = None,
        decision_audit: dict[str, Any] | None = None,
    ) -> None:
        self.steps.append(
            {
                "index": len(self.steps),
                "step": step,
                "metadata": _jsonable(metadata),
                "prompt": prompt,
                "output": _jsonable(output),
                "error": error,
                "elapsed_seconds": round(elapsed_seconds, 3),
                "token_usage_calls": _jsonable(token_usage_calls or []),
                **({"decision_audit": decision_audit} if decision_audit is not None else {}),
            }
        )

    def not_executed(self, step: str, reason: str) -> None:
        self.record_step(
            step=step, prompt="", metadata={}, elapsed_seconds=0,
            decision_audit=skipped(reason),
        )
        audit = RETRIEVAL_AUDIT.get()
        if audit is not None:
            audit.emit("stage_not_executed", stage=step, reason=reason, trace_id=self.trace_id)

    def mark_remaining(self, steps: tuple[str, ...], reason: str) -> None:
        seen = {entry["step"] for entry in self.steps}
        for step in steps:
            if step not in seen:
                self.not_executed(step, reason)

    def write(self, *, status: str, error: str | None = None) -> None:
        self._sha256 = None
        payload = {
            "trace_id": self.trace_id,
            "status": status,
            "error": error,
            "metadata": _jsonable(self.metadata),
            "steps": self.steps,
            **({"retrieval_evidence": self.retrieval_evidence | {
                "root_relative_to_trace": relpath(self.retrieval_root, self.trace_path.parent),
            }} if self.retrieval_evidence else {}),
        }
        self._sha256 = atomic_json(self.trace_path, payload, with_digest=True)

    def result_ref(self) -> dict[str, Any]:
        if self._sha256 is None:
            raise RuntimeError("Trace has not been written")
        return {
            "enabled": True,
            "trace_id": self.trace_id,
            "path": str(self.trace_path),
            "sha256": self._sha256,
        }


def _copy_trace_steps(
    source: LocalTraceRecorder | None,
    target: LocalTraceRecorder | None,
) -> None:
    if source is None or target is None:
        return
    target.steps = copy.deepcopy(source.steps)


def _invoke_structured(
    structured_llm: Any,
    prompt: str,
    *,
    config: dict[str, Any] | None,
    step: str,
    metadata: dict[str, Any] | None = None,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
    diagnostics_enabled: bool = True,
) -> Any:
    prompt = apply_service_focus(prompt)
    fields = {
        "classification_sinapi_class": ("codigo",),
        "functional_group_classification": ("classe", "grupo_funcional_id"),
        "classification_caderno": ("caderno",),
        "caderno_classification_by_functional_group": ("caderno", "grupo_funcional_id"),
        "component_resolution": ("componente",),
        "component_resolution_by_caderno": ("caderno", "componente", "grupo_funcional_id"),
        "global_disambiguation": ("code",),
        "disambiguation": ("code",),
        "llm_rerank": ("code",),
    }.get(step)
    attributes = step == "attribute_resolution"
    instrumented = diagnostics_enabled and (fields is not None or attributes)
    if instrumented:
        prompt = diagnostic_prompt(prompt, fields or (), attributes=attributes)
    audit = {"call_id": uuid4().hex, "stage": step, "http_attempts": []} if instrumented else None
    retrieval = RETRIEVAL_AUDIT.get()
    if retrieval is not None and audit is not None:
        retrieval.emit("linked_model_call", stage=step, call_id=audit["call_id"])
    start_call_index = (
        len(token_usage_collector.calls) if token_usage_collector is not None else 0
    )
    start_time = time.time()
    print(f"    ↳ etapa {step}: iniciando", flush=True)
    token = ACTIVE_CALL.set(audit)
    try:
        result = structured_llm.invoke(prompt, config=config)
        if audit is not None:
            if isinstance(result, dict) and "parsed" in result and "raw" in result:
                raw, error, result = result["raw"], result.get("parsing_error"), result["parsed"]
            else:
                raw, error = None, None
            capture_parsed(audit, result, raw, attributes=attributes)
            audit["execution_status"] = "completed"
            if error is not None:
                raise error
    except Exception as exc:
        if audit is not None:
            audit["execution_status"] = "failed"
            audit.setdefault("functional_parse", "unavailable")
        print(
            f"    ↳ etapa {step}: erro após {time.time() - start_time:.1f}s",
            flush=True,
        )
        if trace_recorder is not None:
            usage_calls = (
                token_usage_collector.calls[start_call_index:]
                if token_usage_collector is not None
                else []
            )
            trace_recorder.record_step(
                step=step,
                prompt=prompt,
                metadata=metadata or {},
                error=str(exc),
                elapsed_seconds=time.time() - start_time,
                token_usage_calls=usage_calls,
                decision_audit=audit,
            )
        raise
    finally:
        ACTIVE_CALL.reset(token)

    print(
        f"    ↳ etapa {step}: concluída em {time.time() - start_time:.1f}s",
        flush=True,
    )
    if trace_recorder is not None:
        usage_calls = (
            token_usage_collector.calls[start_call_index:]
            if token_usage_collector is not None
            else []
        )
        trace_recorder.record_step(
            step=step,
            prompt=prompt,
            metadata=metadata or {},
            output=(
                result.model_dump(exclude={"diagnostico"})
                if isinstance(result, BaseModel) and hasattr(result, "diagnostico") else result
            ),
            elapsed_seconds=time.time() - start_time,
            token_usage_calls=usage_calls,
            decision_audit=audit,
        )
    return result


class DisambiguationCandidate(BaseModel):
    code: str = Field(description="Código SINAPI do ServiçoSinapi escolhido")
    description: str = Field(description="Descrição completa do ServiçoSinapi")
    justification: str = Field(description="Justificativa curta da escolha")


class DisambiguationResult(AuditableResult):
    candidates: list[DisambiguationCandidate] = Field(
        description="ServiçosSinapi mais compatíveis",
    )


def _disambiguation_result_model(disambiguation_top_k: int) -> type[BaseModel]:
    top_k = max(1, int(disambiguation_top_k))

    class DynamicDisambiguationResult(AuditableResult):
        candidates: list[DisambiguationCandidate] = Field(
            max_length=top_k,
            description=f"Até {top_k} Serviço(s) SINAPI mais compatível(is)",
        )

    DynamicDisambiguationResult.__name__ = f"DisambiguationResultTop{top_k}"
    return DynamicDisambiguationResult


def _coerce_disambiguation_result(
    result: BaseModel,
    *,
    disambiguation_top_k: int,
) -> DisambiguationResult:
    top_k = max(1, int(disambiguation_top_k))
    raw = list(getattr(result, "candidates", []) or [])
    candidates = raw[:top_k]
    audit = ValidationAudit("_coerce_disambiguation_result", result)
    audit.limit(raw, top_k - 1)
    return audit.finish(DisambiguationResult(candidates=candidates))


class Classification(BaseModel):
    caderno: str = Field(
        description="Identificador exato do caderno técnico SINAPI. Copie somente o valor do campo caderno, sem classe, grupo, componente, separadores ou metadados.",
        pattern=r"^[^|=]+$",
    )
    componente: str = Field(
        description="Componente central da estrela no KG. Copie somente o nome do componente, sem caderno, grupo, separadores ou metadados.",
        pattern=r"^[^|=]+$",
    )
    trecho: str = Field(description="Trecho do texto original que descreve o item")
    rationale: Optional[str] = Field(default=None, description="Justificativa curta")


class CadernoClassification(BaseModel):
    caderno: str = Field(
        description="Identificador exato do caderno técnico SINAPI. Deve ser somente o valor do campo caderno listado no contexto, sem classe, grupo_funcional_id, grupo_funcional_label, separadores ou metadados.",
        pattern=r"^[^|=]+$",
    )
    classe: Optional[str] = Field(
        default=None,
        description="Código exato da classe SINAPI listado no contexto; não inclua outros campos.",
        pattern=r"^[^|=]+$",
    )
    grupo_funcional_id: Optional[str] = Field(
        default=None,
        description="Identificador exato do grupo funcional quando listado na entrada; não inclua rótulo, classe ou outros metadados.",
        pattern=r"^[^|=]+$",
    )
    grupo_funcional_label: Optional[str] = Field(
        default=None,
        description="Rótulo do grupo funcional quando listado na entrada",
    )
    trecho: str = Field(description="Trecho do texto original que descreve o item")
    rationale: Optional[str] = Field(default=None, description="Justificativa curta")


class CadernoClassificationResult(AuditableResult):
    items: list[CadernoClassification] = Field(description="Itens classificados por caderno")


class SinapiClassCandidate(BaseModel):
    codigo: str = Field(description="Código da classe SINAPI, por exemplo PARE ou FUES")
    descricao: Optional[str] = Field(default=None, description="Descrição da classe SINAPI")
    trecho: str = Field(description="Trecho que sustenta a escolha da classe")
    rationale: Optional[str] = Field(default=None, description="Justificativa curta")


class SinapiClassClassificationResult(AuditableResult):
    classes: list[SinapiClassCandidate] = Field(
        description="Classes SINAPI necessárias para cobrir o texto"
    )


class FunctionalGroupCandidate(BaseModel):
    classe: str = Field(description="Código da classe SINAPI do grupo funcional")
    grupo_funcional_id: str = Field(description="Identificador exato do grupo funcional")
    grupo_funcional_label: Optional[str] = Field(
        default=None,
        description="Rótulo técnico do grupo funcional",
    )
    trecho: str = Field(description="Trecho que sustenta a escolha do grupo funcional")
    rationale: Optional[str] = Field(default=None, description="Justificativa curta")


class FunctionalGroupClassificationResult(AuditableResult):
    groups: list[FunctionalGroupCandidate] = Field(
        default_factory=list,
        description="Grupos funcionais candidatos para cobrir o texto do chunk",
    )
    group: Optional[FunctionalGroupCandidate] = Field(
        default=None,
        description="Campo legado: primeiro grupo funcional candidato",
    )


class TextualProduct(BaseModel):
    product_text: str = Field(description="Texto do chunk processado")
    source_excerpt: str = Field(description="Mesmo texto do chunk, mantido por compatibilidade")
    rationale: Optional[str] = Field(default=None, description="Justificativa curta")


class ComponentResolutionCandidate(BaseModel):
    componente: str = Field(
        description="Componente normalizado exato do caderno técnico. Copie somente o valor listado, sem caderno, grupo, separadores ou metadados.",
        pattern=r"^[^|=]+$",
    )
    rationale: Optional[str] = Field(default=None, description="Justificativa curta")


class ComponentResolutionResult(AuditableResult):
    component_candidates: list[ComponentResolutionCandidate] = Field(
        description="Componentes candidatos para o texto do chunk"
    )


class ClassComponentResolutionCandidate(BaseModel):
    caderno: str = Field(
        description="Identificador exato do caderno técnico de origem. Copie somente o valor do campo caderno listado, sem componente, classe, grupo, separadores ou metadados.",
        pattern=r"^[^|=]+$",
    )
    componente: str = Field(
        description="Componente normalizado exato do caderno técnico. Copie somente o valor do campo componente listado, sem caderno, grupo, separadores ou metadados.",
        pattern=r"^[^|=]+$",
    )
    grupo_funcional_id: Optional[str] = Field(
        default=None,
        description="Identificador exato do grupo funcional quando listado na entrada; não inclua rótulo, classe ou outros metadados.",
        pattern=r"^[^|=]+$",
    )
    grupo_funcional_label: Optional[str] = Field(
        default=None,
        description="Rótulo do grupo funcional quando listado na entrada",
    )
    rationale: Optional[str] = Field(default=None, description="Justificativa curta")


class ClassComponentResolutionResult(AuditableResult):
    component_candidates: list[ClassComponentResolutionCandidate] = Field(
        description="Pares caderno/componente candidatos para o texto do chunk"
    )


class AttributeResolutionResult(AuditableResult):
    attributes: list["ResolvedAttribute"] = Field(default_factory=list)
    rationale: Optional[str] = Field(default=None, description="Justificativa curta")


class ComponentAttributeCandidate(BaseModel):
    componente: str = Field(description="Componente normalizado do caderno técnico")
    attributes: list["ResolvedAttribute"] = Field(default_factory=list)
    rationale: Optional[str] = Field(default=None, description="Justificativa curta")


class ResolvedAttribute(BaseModel):
    name: str = Field(description="Nome exato do atributo na referência")
    value: Optional[str] = Field(
        default=None,
        description="Valor exato da referência, ou null quando não houver evidência",
    )


class ProductResolutionResult(BaseModel):
    component_candidates: list[ComponentAttributeCandidate] = Field(
        description="Componentes candidatos com atributos para o texto do chunk"
    )


class ClassificationResult(BaseModel):
    items: list[Classification] = Field(description="Itens classificados")


SINAPI_CLASSIFICATION_PROMPT = """Você é um assistente técnico especializado em construção civil.

TAREFA
Identificar quais classes SINAPI são necessárias para classificar o texto do chunk.

ESCOPO DA ETAPA
Use apenas os códigos de classe listados no contexto.

REGRAS
1. O texto do chunk é o alvo da classificação.
2. Retorne classes=[] se o texto não contiver especificação concreta de insumo ou serviço construtivo.
3. Não classifique sumários, índices, listas de seções com página, cabeçalhos, placeholders, textos administrativos ou títulos sem descrição técnica.
   Textos administrativos incluem orientações gerais do projeto, responsabilidades do contratante/convenente, uso do documento, processo licitatório, contatos institucionais e exigências legais genéricas. Quando termos técnicos aparecerem apenas como responsabilidades, escopo geral, providências futuras ou informações que o município/convenente deve providenciar, não os classifique.
4. Trate as classes como candidatas para as próximas etapas. Para cada serviço-alvo, identifique a ação ou o fornecimento pedido e o objeto dessa ação. Use a finalidade ou o sistema indicado no texto para interpretar o alvo. Material, local, aplicações e itens citados no contexto ajudam quando caracterizam o alvo.
   Inclua cada classe cujo escopo contenha uma família tecnicamente compatível com o serviço. Se duas classes comportarem o mesmo alvo e o texto não fornecer uma característica que permita excluir uma delas, mantenha as duas como candidatas. A justificativa de cada candidata deve citar a ação, o objeto ou a finalidade que sustenta a compatibilidade.
   Quando a descrição do alvo usa uma designação que pode ocorrer em mais de um sistema, use títulos e hierarquia do próprio documento como evidência auxiliar se descrevem o mesmo alvo. Antes de fechar a lista, verifique os componentes por caderno nas outras classes relacionadas ao objeto. Uma finalidade ou localização em comum, por si só, não exclui uma classe com componente compatível.
5. Não invente classe. Em cada item de classes, use um código da lista.
6. Quando houver divergência entre título/hierarquia e descrição técnica, priorize a ação técnica explícita do corpo do texto. O título/hierarquia é contexto auxiliar e não deve prevalecer sobre o serviço efetivamente prescrito.
7. Em trecho, copie a frase ou expressão que sustenta a classe.
8. Em rationale, explique em uma frase curta por que essa classe é necessária.

Classes SINAPI disponíveis:
{context}

Texto do chunk:
{text}

FORMATO DA RESPOSTA
Responda em JSON válido, obedecendo ao schema estruturado solicitado.
Retorne somente o objeto JSON final.
Não escreva raciocínio, análise, markdown, comentários ou texto fora do JSON.
Cada item em classes deve conter obrigatoriamente os campos codigo, descricao, trecho e rationale.
Use os nomes de campos exatamente como definidos no schema estruturado.
"""


FUNCTIONAL_GROUP_CLASSIFICATION_PROMPT = """Você é um assistente técnico especializado em construção civil.

TAREFA
Escolher grupo(s) funcional(is) compatível(is) com o texto do chunk.

ESCOPO DA ETAPA
O texto já foi classificado em classe SINAPI. Use apenas os grupos funcionais listados no contexto.
Quando houver cadernos_associados ou componentes_associados no contexto, use-os apenas como evidência auxiliar do escopo do grupo funcional; não escolha caderno nem componente nesta etapa.

REGRAS
1. O texto do chunk é o alvo da classificação.
2. Retorne groups=[] se nenhum grupo funcional listado for compatível com evidência técnica objetiva.
3. Não invente grupo funcional. Em cada item de groups, use um grupo_funcional_id da lista.
4. Retorne grupos funcionais compatíveis com o núcleo técnico principal, ordenados do mais provável para o menos provável.
5. Não escolha grupo apenas por associação ampla da classe SINAPI; use função técnica do item, aplicação e termos do texto.
6. Escolha grupos funcionais compatíveis com o núcleo técnico principal da descrição.
7. Não escolha grupo funcional apenas porque a descrição menciona conexão, acessório, material, dimensão, posição, geometria ou detalhe construtivo secundário, quando esses elementos não forem o item principal descrito.
8. Evidência técnica objetiva pode vir dos termos do texto e também do label, escopo, grupos SINAPI, cadernos_associados ou componentes_associados do grupo listado.
9. Use cadernos_associados e componentes_associados apenas para reconhecer a família técnica coberta pelo grupo; não escolha nem retorne caderno ou componente nesta etapa.
10. Quando o texto nomear explicitamente o componente técnico principal do item, e esse componente aparecer nos componentes_associados de um grupo funcional listado, trate isso como evidência objetiva de compatibilidade do grupo, desde que não haja contradição com o label, escopo ou cadernos_associados.
11. Não retorne groups=[] apenas porque o texto omite aplicação, local de instalação ou contexto executivo, quando o núcleo técnico principal do texto estiver coberto por componentes_associados de algum grupo listado.
12. Em trecho, copie a frase ou expressão que sustenta o grupo funcional.
13. Em rationale, explique em uma frase curta por que o texto pertence ao grupo.
14. Quando o contexto trouxer exemplos de serviços, use essa evidência do catálogo para interpretar o alcance do grupo. Não substitua a organização efetivamente apresentada por uma classificação genérica de memória. Os exemplos não restringem o grupo aos serviços exemplificados.
15. A referência catalogo_tipos complementa os exemplos com os tipos efetivamente cadastrados. Quando uma descrição de tipo identifica o sistema técnico citado no texto, use esse vínculo específico com o grupo. Não substitua essa correspondência por outro grupo que apenas compartilhe uma palavra genérica.

Grupos funcionais disponíveis:
{context}

Texto do chunk:
{text}

FORMATO DA RESPOSTA
Responda em JSON válido, obedecendo ao schema estruturado solicitado.
Retorne somente o objeto JSON final.
Não escreva raciocínio, análise, markdown, comentários ou texto fora do JSON.
A saída é o campo groups. Quando houver grupo compatível, cada item deve preencher classe, grupo_funcional_id, grupo_funcional_label, trecho e rationale.
Os campos classe, grupo_funcional_id e grupo_funcional_label identificam cada grupo funcional escolhido e devem ser copiados da mesma linha do contexto.
Use os nomes de campos exatamente como definidos no schema estruturado.
"""


CADERNO_CLASSIFICATION_PROMPT = """Você é um assistente técnico especializado em construção civil.

TAREFA
Identificar cadernos técnicos SINAPI compatíveis com o texto do chunk.

ESCOPO DA ETAPA
Use apenas cadernos técnicos listados. Quando o contexto trouxer grupo_funcional_id, preserve exatamente esse vínculo. Não escolha componente nesta etapa.
Esta etapa gera hipóteses candidatas para processamento posterior; a decisão final entre cadernos será feita depois pela desambiguação global com candidatos do KG.

REGRAS
1. O texto do chunk é o alvo da classificação.
2. Retorne items=[] se o texto não contiver especificação concreta de insumo ou serviço construtivo.
3. Não classifique sumários, índices, listas de seções com página, cabeçalhos, placeholders, textos administrativos ou títulos sem descrição técnica.
   Textos administrativos incluem orientações gerais do projeto, responsabilidades do contratante/convenente, uso do documento, processo licitatório, contatos institucionais e exigências legais genéricas. Quando termos técnicos aparecerem apenas como responsabilidades, escopo geral, providências futuras ou informações que o município/convenente deve providenciar, não os classifique.
   Isso inclui textos compostos majoritariamente por títulos numerados hierarquicamente, como "19", "19.1", "19.2", ou por linhas de título seguidas de número de página.
4. Classifique apenas o texto fornecido; não invente itens.
5. Retorne todos os cadernos tecnicamente compatíveis com evidência textual objetiva.
6. Não retorne cadernos apenas por associação ampla de tema, classe SINAPI ou vocabulário genérico.
7. Favoreça recall nesta etapa: retorne cadernos cujo escopo mencione uma família de item compatível com o texto, mesmo que o contexto de aplicação do caderno não esteja explicitamente informado, desde que não haja contradição objetiva.
8. Não descarte um caderno apenas porque o texto é curto ou omite o local/contexto de aplicação; descarte apenas quando o escopo do caderno contradizer objetivamente o texto.
9. Quando houver divergência entre título/hierarquia e descrição técnica, priorize a ação técnica explícita do corpo do texto. O título/hierarquia é contexto auxiliar e não deve prevalecer sobre o serviço efetivamente prescrito.
10. Quando a linha do caderno tiver grupo_funcional_id, copie exatamente grupo_funcional_id, grupo_funcional_label e classe no resultado.
11. Use o escopo do caderno como principal critério para diferenciar cadernos do mesmo grupo funcional.
12. Escolha cadernos compatíveis com o núcleo técnico principal da descrição.
13. Não escolha caderno apenas porque a descrição menciona conexão, acessório, material, dimensão, posição, geometria ou detalhe construtivo secundário, quando esses elementos não forem o item principal descrito.
14. Quando o contexto listar componentes_associados, use-os apenas como evidência auxiliar do escopo técnico do caderno; não escolha componente nesta etapa.
15. O nome, escopo, componentes_associados e metadados do caderno são evidência objetiva de compatibilidade quando representam a família técnica do núcleo principal do texto.
16. Quando mais de um caderno listado for compatível com o núcleo técnico principal e não houver contradição objetiva, retorne todos eles.
17. Não descarte caderno compatível apenas porque outro caderno do mesmo grupo também parece plausível; descarte somente por contradição objetiva ou ausência de relação com o núcleo técnico principal.
18. Em trecho, copie a frase completa que descreve o item.
19. Em rationale, escreva uma frase curta citando o termo que levou ao caderno.
20. Campos identificadores devem ser atômicos: valores de caderno, classe e grupo_funcional_id não podem conter "|", "=", JSON serializado, rótulos de outros campos ou texto de escopo.
21. Exemplo de erro: "caderno": "SINAPI-CT-X | classe=INEL". Exemplo correto: "caderno": "SINAPI-CT-X", "classe": "INEL".

Cadernos técnicos disponíveis, com escopo compacto quando houver:
{context}

Texto do chunk:
{text}

FORMATO DA RESPOSTA
Os campos caderno, classe, grupo_funcional_id e grupo_funcional_label são campos separados. Nunca concatene esses campos.
No campo caderno, copie somente o valor de "caderno" listado no contexto. Não inclua classe, grupo_funcional_id, grupo_funcional_label, escopo, separadores ou metadados.
No campo classe, copie somente o valor de "classe". No campo grupo_funcional_id, copie somente o valor de "grupo_funcional_id".
Responda em JSON válido, obedecendo ao schema estruturado solicitado.
Retorne somente o objeto JSON final.
Não escreva raciocínio, análise, markdown, comentários ou texto fora do JSON.
"""


COMPONENT_RESOLUTION_PROMPT = """Você é um assistente técnico especializado em construção civil.

CONTEXTO DA ETAPA
O texto do chunk já foi classificado dentro do caderno técnico:
- Caderno técnico: {caderno}
- Texto do chunk: {product_text}

TAREFA
Escolher componente(s) normalizado(s) candidato(s) para o texto do chunk. Não extraia atributos nesta etapa.

Trecho classificado:
{classified_excerpt}

Componentes normalizados disponíveis no caderno:
{components}

Os exemplos de serviço acima vêm do KG e servem apenas como apoio semântico para diferenciar componentes normalizados semelhantes.
Não escolha um componente apenas porque o exemplo parece próximo; escolha pelo componente mais compatível com o texto.

REGRAS
1. Use apenas componentes normalizados listados.
2. O texto do chunk é o alvo da resolução.
3. Escolha o componente que representa o núcleo técnico principal da descrição.
4. Quando a descrição mencionar um item principal acompanhado de conexão, acessório, material, dimensão, posição, geometria ou detalhe construtivo, trate esses elementos como contexto ou atributos, exceto quando eles forem claramente o item principal descrito.
5. Retorne múltiplos component_candidates apenas quando o núcleo técnico principal for ambíguo ou quando houver componentes semelhantes compatíveis e a característica que diferencia esses componentes não estiver informada no texto.
6. Não crie novo item aqui.
7. Se nenhum componente for compatível, retorne component_candidates=[].
8. Se houver match textual claro com um componente, retorne esse componente mesmo que nenhum atributo possa ser preenchido depois.
9. Ao escolher entre componentes semelhantes do mesmo caderno, use a denominação técnica mais específica explicitamente presente no texto ou no comando principal do trecho. Não substitua um termo técnico específico por um componente mais genérico apenas por similaridade ampla com material, função ou família construtiva.
10. O valor de componente não pode conter "|", "=", nome de caderno, grupo_funcional_id ou texto explicativo.

FORMATO DA RESPOSTA
No campo componente, copie somente o nome exato do componente normalizado listado. Não inclua caderno, grupo, separadores ou metadados dentro do campo componente.
Responda em JSON válido, obedecendo ao schema estruturado solicitado.
Retorne somente o objeto JSON final.
A resposta deve ser um objeto JSON com a chave component_candidates; não retorne uma lista direta.
Não escreva raciocínio, análise, markdown, comentários ou texto fora do JSON.
"""


CLASS_COMPONENT_RESOLUTION_PROMPT = """Você é um assistente técnico especializado em construção civil.

CONTEXTO DA ETAPA
O texto do chunk já foi classificado em classe SINAPI, grupo funcional e caderno técnico:
- Classe SINAPI: {classe_codigo}
- Texto do chunk: {product_text}

TAREFA
Escolher pares caderno/componente normalizado candidatos para o texto do chunk dentro dos cadernos já selecionados.

Pares caderno/componente normalizado disponíveis neste bloco:
{components}

REGRAS DE SELEÇÃO
1. Use apenas pares caderno/componente normalizado listados neste bloco.
2. O texto do chunk é o alvo da resolução.
3. Retorne component_candidates=[] se nenhum par do bloco for compatível.
4. Escolha pares compatíveis por evidência técnica do texto, não por associação ampla de tema.
5. Escolha o par caderno/componente que representa o núcleo técnico principal da descrição.
6. Quando a descrição mencionar um item principal acompanhado de conexão, acessório, material, dimensão, posição, geometria ou detalhe construtivo, trate esses elementos como contexto ou atributos, exceto quando eles forem claramente o item principal descrito.
7. Pode escolher múltiplos pares apenas quando o núcleo técnico principal for ambíguo ou quando componentes de cadernos diferentes ou do mesmo caderno representarem alternativas técnicas compatíveis para esse núcleo.
8. Não descarte um par apenas porque o texto é curto ou omite o contexto de aplicação do caderno; descarte apenas quando houver contradição objetiva com o texto.
9. Não extraia atributos nesta etapa.
10. Retorne os pares em ordem de plausibilidade técnica, do mais compatível para o menos compatível.
11. Se a linha escolhida tiver grupo_funcional_id, copie exatamente esse valor no resultado.
12. Em rationale, explique em uma frase curta a evidência técnica que sustenta o par escolhido.
13. Campos identificadores devem ser atômicos: caderno, componente e grupo_funcional_id não podem conter "|", "=", JSON serializado, rótulos de outros campos ou texto explicativo.
14. Exemplo de erro: "caderno": "SINAPI-CT-X | componente=Y". Exemplo correto: "caderno": "SINAPI-CT-X", "componente": "Y".
15. Ao comparar componentes compatíveis, priorize cobertura dos componentes tecnicamente plausíveis com evidência textual objetiva. Quando um componente genérico e um componente mais específico forem ambos compatíveis com o texto, retorne ambos, mesmo que o genérico pareça representar o núcleo principal. Inclua o componente mais específico quando ele incorporar qualificadores explícitos e tecnicamente discriminantes do texto, desde que não contradiga a descrição. Não inclua componentes apenas por associação ampla de tema.
16. A função e a aplicação explicitamente prescritas podem distinguir um componente específico de outro genérico do mesmo material. Confira esses termos em todo o texto, inclusive no campo Aplicação. Não descarte o componente específico como detalhe secundário quando ele representa o próprio serviço executado. Exemplos do KG ajudam a interpretar o componente, mas não fornecem características ausentes do texto.

FORMATO DA RESPOSTA
Responda em JSON válido, obedecendo ao schema estruturado solicitado.
Retorne somente o objeto JSON final.
A resposta deve ser um objeto JSON com a chave component_candidates; não retorne uma lista direta.
Não escreva raciocínio, análise, markdown, comentários ou texto fora do JSON.
Os campos caderno, componente, grupo_funcional_id e grupo_funcional_label são campos separados. Nunca concatene esses campos.
No campo caderno, copie somente o valor de "caderno" listado no bloco. No campo componente, copie somente o valor de "componente" listado no bloco.
Não inclua classe, componente, grupo_funcional_id, grupo_funcional_label, separadores ou metadados dentro do campo caderno.
"""


DEFAULT_FUNCTIONAL_GROUP_TOP_K: int | None = None
DEFAULT_CADERNO_TOP_K: int | None = None
DEFAULT_COMPONENT_TOP_K: int | None = None


ATTRIBUTE_RESOLUTION_PROMPT = """Você é um assistente técnico especializado em construção civil.

CONTEXTO DA ETAPA
O componente normalizado do texto do chunk já foi identificado:
- Caderno técnico: {caderno}
- Componente normalizado: {componente}
- Texto do chunk: {product_text}

TAREFA
Extrair atributos apenas do texto do chunk. Não troque o componente nesta etapa.
Não escolha componente original nesta etapa.

Combinações válidas de atributos para o componente normalizado:
{reference}

Exemplo de combinação com composição SINAPI:
{example}

REGRAS
1. Use apenas chaves de atributos que aparecem nas combinações do componente.
2. O texto do chunk é o alvo da extração.
3. Não extraia atributo de outro item que não esteja no texto.
4. Respeite as combinações válidas. Um valor de atributo só é válido no contexto da combinação em que aparece.
5. Se o texto sustentar uma combinação por sinônimo claro, retorne exatamente os valores escritos na referência, preservando qualificadores e prefixos do rótulo.
6. Não use valores da referência como chute. Atributos sem evidência objetiva no texto devem ser null ou omitidos. Valores técnicos normalizados da referência só devem ser usados quando houver correspondência explícita ou expressamente equivalente no texto.
7. Não converta valor quantitativo do texto para rótulo categórico da referência sem uma regra objetiva de equivalência presente no contexto da etapa.
8. Use o exemplo de combinação e seus subitens como evidência auxiliar para entender como os atributos normalizados da referência se relacionam com descrições técnicas reais. Quando o texto trouxer informação equivalente ao padrão do exemplo, aplique o mesmo critério de correspondência aos atributos.
9. Retorne somente chaves que aparecem literalmente como atributos possíveis nas combinações válidas do componente. Não crie nova chave para reorganizar semanticamente um valor já representado por outra chave válida.

FORMATO DA RESPOSTA
Responda em JSON válido, obedecendo ao schema estruturado solicitado.
Retorne somente o objeto JSON final.
Não escreva raciocínio, análise, markdown, comentários ou texto fora do JSON.
"""


def _langfuse_config(
    *,
    enabled: bool,
    step: str,
    model_key: str,
    metadata: dict[str, Any] | None = None,
    token_usage_collector: TokenUsageCollector | None = None,
) -> dict[str, Any] | None:
    callbacks: list[BaseCallbackHandler] = []
    if token_usage_collector is not None:
        callbacks.append(
            token_usage_collector.callback_for_step(
                step=step,
                model_key=model_key,
                metadata=metadata,
            )
        )
    if not enabled and not callbacks:
        return None
    try:
        from langfuse.langchain import CallbackHandler
    except ImportError as exc:
        if enabled:
            raise RuntimeError(
                "Langfuse solicitado, mas o pacote langfuse não está instalado."
            ) from exc
    else:
        if enabled:
            callbacks.append(CallbackHandler())

    if not enabled:
        return {"callbacks": callbacks}

    raw_metadata = {
        "chain": "chain_kg",
        "step": step,
        "model_key": model_key,
        **(metadata or {}),
    }
    return {
        "callbacks": callbacks,
        "run_name": f"chain_kg_{step}",
        "tags": ["chain_kg", step, model_key],
        "metadata": {key: str(value) for key, value in raw_metadata.items()},
    }


def _build_component_reference(
    component: str,
    combinations: list[dict[str, str]],
) -> str:
    lines = [f"Componente: {component}"]
    if not combinations:
        lines.append("  - sem combinações de atributos cadastradas")
        return "\n".join(lines)
    for attrs in combinations:
        parts = [f"{key}={value}" for key, value in sorted(attrs.items())]
        lines.append(f"  - {' | '.join(parts)}")
    return "\n".join(lines)


def _build_caderno_reference(kg_store: KGStoreProtocol, caderno: str) -> str:
    blocks = []
    for component in kg_store.list_components(caderno):
        combinations = kg_store.get_component_attribute_combinations(caderno, component)
        blocks.append(_build_component_reference(component, combinations))
    return "\n\n".join(blocks) if blocks else "Nenhum componente cadastrado para este caderno."


def _build_attribute_resolution_example(
    *,
    kg_store: KGStoreProtocol,
    caderno: str,
    componente: str,
    combinations: list[dict[str, str]],
    functional_group_id: str | None = None,
) -> str:
    if not combinations:
        return "Nenhum exemplo disponível."

    example_attrs = combinations[0]
    original_components = kg_store.original_components_for_normalized(caderno, componente)
    candidate = next((
        candidate
        for original_component in original_components or [componente]
        for candidate in kg_store.search_services(
            caderno=caderno, componente=original_component, attributes=example_attrs, limit=None,
            functional_group_id=functional_group_id,
        )
        if all(candidate.attributes.get(name) == value or candidate.matched_attributes.get(name) == value
               for name, value in example_attrs.items())
    ), None)
    if candidate is None:
        return _build_component_reference(componente, [example_attrs])
    lines = [
        _build_component_reference(componente, [example_attrs]),
        f"Descrição da composição: {candidate.descricao}",
    ]
    if candidate.composition_items:
        lines.append("Subitens da composição:")
        for item in candidate.composition_items:
            lines.append(f"- {item}")
    return "\n".join(lines)


def _combination_matches_exclusion(
    combination: dict[str, str],
    exclusion: dict[str, str],
) -> bool:
    if not exclusion:
        return False
    return all(combination.get(key) == value for key, value in exclusion.items())


def _exclude_attribute_combinations(
    combinations: list[dict[str, str]],
    exclusions: list[dict[str, str]] | None,
) -> list[dict[str, str]]:
    if not exclusions:
        return combinations
    return [
        combination
        for combination in combinations
        if not any(
            _combination_matches_exclusion(combination, exclusion)
            for exclusion in exclusions
        )
    ]


def _build_component_list_reference(kg_store: KGStoreProtocol, caderno: str) -> str:
    components = kg_store.list_components(caderno)
    if not components:
        return "Nenhum componente cadastrado para este caderno."

    lines: list[str] = []
    for component in components:
        lines.append(f"- {component}")
        original_components = kg_store.original_components_for_normalized(caderno, component)
        example_component = original_components[0] if original_components else component
        examples = kg_store.search_services(
            caderno=caderno,
            componente=example_component,
            attributes={},
            limit=1,
        )
        if examples:
            lines.append(f"  Exemplo KG: {examples[0].descricao}")
    return "\n".join(lines)


def _build_filtered_component_list_reference(
    kg_store: KGStoreProtocol,
    caderno: str,
    components: list[str],
) -> str:
    if not components:
        return "Nenhum componente disponível para este caderno após aplicar rejeições."

    lines: list[str] = []
    for component in components:
        lines.append(f"- {component}")
        original_components = kg_store.original_components_for_normalized(caderno, component)
        example_component = original_components[0] if original_components else component
        examples = kg_store.search_services(
            caderno=caderno,
            componente=example_component,
            attributes={},
            limit=1,
        )
        if examples:
            lines.append(f"  Exemplo KG: {examples[0].descricao}")
    return "\n".join(lines)


def _format_context_list(values: list[str]) -> str:
    return "\n".join(f"- {value}" for value in values)


def _append_resolution_feedback(prompt: str, feedback: str | None) -> str:
    if not feedback:
        return prompt
    return f"""Esta etapa está sendo executada novamente porque uma execução anterior foi revisada depois da desambiguação.
{feedback}

Refaça a tarefa corrigindo apenas os problemas objetivos apontados. Mantenha o restante se estiver correto.

{prompt}
"""


def _merge_branch_disambiguations(
    disambiguations: list[DisambiguationResult],
) -> DisambiguationResult | None:
    merged: list[DisambiguationCandidate] = []
    seen_codes: set[str] = set()
    for disambiguation in disambiguations:
        for candidate in disambiguation.candidates:
            if candidate.code in seen_codes:
                continue
            seen_codes.add(candidate.code)
            merged.append(candidate)
    if not merged:
        return None
    return DisambiguationResult(candidates=merged)


def _max_candidate_score(candidates: list[ServiceCandidate]) -> int:
    if not candidates:
        return 0
    return max(candidate.score for candidate in candidates)


def _format_sinapi_class_context(classes: dict[str, str]) -> str:
    return "\n".join(
        f"- {code}: {description}" if description else f"- {code}"
        for code, description in sorted(classes.items())
    )


def _add_catalogue_components_to_class_context(
    classes: dict[str, str],
    entries: list[dict[str, str]],
) -> dict[str, str]:
    by_class: dict[str, dict[str, set[str]]] = {}
    for entry in entries:
        code = entry["classe"]
        if code in classes:
            books = by_class.setdefault(code, {})
            books.setdefault(entry["caderno"], set()).add(entry["componente"])

    context = classes.copy()
    for code, books in by_class.items():
        lines = ["  Componentes por caderno nesta classe:"]
        for book, components in sorted(books.items()):
            name = book.removeprefix("SINAPI-CT-").replace("-", " ").title()
            lines.append(f"  {name}: {', '.join(sorted(components))}")
        context[code] = "\n".join([context[code], *lines])
    return context


def _normalize_allowed_sinapi_classes(
    allowed_sinapi_classes: list[str] | None,
    available_classes: dict[str, str],
) -> dict[str, str]:
    if not allowed_sinapi_classes:
        return available_classes

    normalized_codes = []
    for code in allowed_sinapi_classes:
        normalized = code.strip().upper()
        if normalized and normalized not in normalized_codes:
            normalized_codes.append(normalized)

    unknown_codes = [code for code in normalized_codes if code not in available_classes]
    if unknown_codes:
        known_codes = ", ".join(sorted(available_classes))
        raise ValueError(
            f"Classes SINAPI inválidas: {', '.join(unknown_codes)}. "
            f"Classes disponíveis: {known_codes}"
        )

    return {code: available_classes[code] for code in normalized_codes}


def _filter_sinapi_class_result(
    result: SinapiClassClassificationResult | None,
    *,
    allowed_codes: set[str],
) -> SinapiClassClassificationResult:
    merged: list[SinapiClassCandidate] = []
    seen: set[str] = set()
    audit = ValidationAudit("_filter_sinapi_class_result", result)
    raw = result.classes if result else []
    for position, candidate in enumerate(raw):
        code = candidate.codigo.strip().upper()
        if code not in allowed_codes or code in seen:
            audit.item(candidate, position, "deduplicated" if code in seen else "rejected",
                       "classe_duplicada" if code in seen else "classe_nao_oferecida")
            continue
        seen.add(code)
        merged.append(
            SinapiClassCandidate(
                codigo=code,
                descricao=candidate.descricao,
                trecho=candidate.trecho,
                rationale=candidate.rationale,
            )
        )
        audit.accept(candidate, position, merged[-1], len(merged) - 1)
    return audit.finish(
        SinapiClassClassificationResult(classes=merged),
        offered=[{"codigo": code} for code in sorted(allowed_codes)],
        indicated=raw, accepted=merged, fields=("codigo",),
    )


def _component_catalog_context(
    kg_store: KGStoreProtocol,
    caderno: str,
    componente: str,
    group_id: str | None,
) -> dict[str, Any]:
    examples: list[ServiceCandidate] = []
    for original in kg_store.original_components_for_normalized(caderno, componente):
        examples.extend(kg_store.search_services(
            caderno=caderno, componente=original, attributes={}, limit=None,
            functional_group_id=group_id,
        ))
    ordered = sorted(examples, key=lambda item: item.codigo_sinapi)
    descriptions = dict.fromkeys(
        candidate.descricao
        for candidate in ordered
        if candidate.descricao
    )
    types: dict[tuple[tuple[str, str], ...], dict[str, Any]] = {}
    for candidate in ordered:
        type_attributes = {
            key: value for key, value in candidate.attributes.items()
            if key.upper().startswith('TIPO')
            or key.upper() in {'MATERIAL', 'COMPOSICAO', 'ELEMENTO'}
        }
        if type_attributes:
            signature = tuple(sorted(type_attributes.items()))
            types.setdefault(signature, {
                'componente': componente,
                'atributos_de_tipo': type_attributes,
                'descricao': candidate.descricao,
            })
    return {'exemplos_servico': list(descriptions)[:3], 'catalogo_tipos': list(types.values()),
            'evidencias_composicoes': composition_evidence(ordered, componente)}


def _functional_groups_for_classes(
    kg_store: KGStoreProtocol,
    class_codes: list[str],
) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    evidence: dict[tuple[str, str], list[dict[str, Any]]] = {}
    seen: set[tuple[str, str]] = set()
    for class_code in class_codes:
        for group in kg_store.list_functional_groups(class_code):
            group_id = str(group.get("grupo_funcional_id") or "").strip()
            classe = str(group.get("classe") or class_code).strip().upper()
            if not group_id:
                continue
            signature = (classe, group_id)
            if signature in seen:
                continue
            seen.add(signature)
            component_entries = [
                entry
                for entry in kg_store.component_entries_by_functional_group(group_id)
                if str(entry.get("classe") or "").strip().upper() == classe
            ]
            cadernos_associados = sorted(
                {
                    str(entry.get("caderno") or "").strip()
                    for entry in component_entries
                    if str(entry.get("caderno") or "").strip()
                }
            )
            componentes_associados = sorted(
                {
                    str(entry.get("componente") or "").strip()
                    for entry in component_entries
                    if str(entry.get("componente") or "").strip()
                }
            )
            catalog_contexts = [
                _component_catalog_context(kg_store, entry['caderno'], entry['componente'], group_id)
                for entry in component_entries
            ]
            evidence[signature] = [item for context in catalog_contexts
                                   for item in context['evidencias_composicoes']]
            groups.append(
                {
                    "classe": classe,
                    "grupo_funcional_id": group_id,
                    "grupo_funcional_label": str(group.get("grupo_funcional_label") or "").strip(),
                    "grupos_sinapi": list(group.get("grupos_sinapi") or []),
                    "cadernos_associados": cadernos_associados,
                    "componentes_associados": componentes_associados,
                    "exemplos_servico": [
                        description
                        for context in catalog_contexts
                        for description in context['exemplos_servico']
                    ],
                    'catalogo_tipos': [item for context in catalog_contexts for item in context['catalogo_tipos']],
                }
            )
    facts = exclusive_group_subitems(groups, evidence)
    for group in groups:
        group["subitens_de_composicoes_catalogadas"] = facts[(group["classe"], group["grupo_funcional_id"])]
    return sorted(groups, key=lambda item: (item["classe"], item["grupo_funcional_id"]))


def _format_functional_group_context(groups: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for group in groups:
        grupos_sinapi = ", ".join(group.get("grupos_sinapi") or [])
        suffix = f" | grupos_sinapi={grupos_sinapi}" if grupos_sinapi else ""
        cadernos = ", ".join(group.get("cadernos_associados") or [])
        cadernos_suffix = f" | cadernos_associados={cadernos}" if cadernos else ""
        componentes = ", ".join(group.get("componentes_associados") or [])
        componentes_suffix = (
            f" | componentes_associados={componentes}" if componentes else ""
        )
        types = group.get('catalogo_tipos') or []
        types_suffix = f" | catalogo_tipos={json.dumps(types, ensure_ascii=False)}" if types else ""
        facts = group.get('subitens_de_composicoes_catalogadas') or []
        facts_suffix = (
            ' | subitens_de_composicoes_catalogadas=' + json.dumps(
                [{'componente': item['componente'], 'descricao': item['descricao']} for item in facts],
                ensure_ascii=False,
            ) if facts else ''
        )
        lines.append(
            "- "
            f"classe={group['classe']} | "
            f"grupo_funcional_id={group['grupo_funcional_id']} | "
            f"label={group['grupo_funcional_label']}"
            f"{suffix}"
            f"{cadernos_suffix}"
            f"{componentes_suffix}"
            f"{types_suffix}"
            f"{facts_suffix}"
        )
    return "\n".join(lines)


def _merge_functional_group_results(
    result: FunctionalGroupClassificationResult | None,
    *,
    allowed_groups: list[dict[str, Any]],
    top_k: int | None = None,
) -> FunctionalGroupClassificationResult:
    allowed_by_signature: dict[tuple[str, str], dict[str, Any]] = {}
    allowed_by_id: dict[str, dict[str, Any]] = {}
    duplicate_ids: set[str] = set()
    for group in allowed_groups:
        group_id = str(group.get("grupo_funcional_id") or "").strip()
        classe = str(group.get("classe") or "").strip().upper()
        if not group_id or not classe:
            continue
        allowed_by_signature[(classe, group_id)] = group
        if group_id in allowed_by_id:
            duplicate_ids.add(group_id)
        else:
            allowed_by_id[group_id] = group
    raw_candidates: list[FunctionalGroupCandidate] = []
    if result:
        raw_candidates.extend(result.groups or [])
        if result.group is not None:
            raw_candidates.append(result.group)

    selected: list[FunctionalGroupCandidate] = []
    seen: set[tuple[str, str]] = set()
    audit = ValidationAudit("_merge_functional_group_results", result)
    for position, candidate in enumerate(raw_candidates):
        group_id = candidate.grupo_funcional_id.strip()
        classe = candidate.classe.strip().upper()
        group = allowed_by_signature.get((classe, group_id))
        if group is None and group_id not in duplicate_ids:
            group = allowed_by_id.get(group_id)
        if group is None:
            audit.item(candidate, position, "rejected", "classe_e_grupo_sem_associacao_admissivel")
            continue
        signature = (str(group["classe"]).strip().upper(), group_id)
        if signature in seen:
            audit.item(candidate, position, "deduplicated", "classe_e_grupo_ja_aceitos")
            continue
        seen.add(signature)
        selected.append(
            FunctionalGroupCandidate(
                classe=str(group["classe"]),
                grupo_funcional_id=group_id,
                grupo_funcional_label=str(group.get("grupo_funcional_label") or ""),
                trecho=candidate.trecho,
                rationale=candidate.rationale,
            )
        )
        audit.accept(candidate, position, selected[-1], len(selected) - 1)
        if top_k is not None and len(selected) >= top_k:
            audit.limit(raw_candidates, position)
            break

    first = selected[0] if selected else None
    return audit.finish(
        FunctionalGroupClassificationResult(groups=selected, group=first),
        offered=allowed_groups, indicated=raw_candidates, accepted=selected,
        fields=("classe", "grupo_funcional_id"),
    )


def _functional_group_result_as_list(
    result: FunctionalGroupClassificationResult,
) -> list[FunctionalGroupCandidate]:
    if result.groups:
        return result.groups
    return [result.group] if result.group is not None else []


def _format_caderno_context(context: str) -> str:
    cadernos: list[str] = []
    seen: set[str] = set()
    for line in context.splitlines():
        caderno = line.split(":", 1)[0].strip()
        if caderno.startswith("- "):
            caderno = caderno[2:].strip()
        if not caderno or caderno in seen:
            continue
        seen.add(caderno)
        cadernos.append(caderno)
    return "\n".join(f"- {caderno}" for caderno in cadernos)


def _compact_scope(scope: str, *, max_chars: int = 450) -> str:
    scope = " ".join((scope or "").split())
    if len(scope) <= max_chars:
        return scope
    return scope[: max_chars - 1].rstrip() + "…"


def _format_caderno_context_with_scopes(
    kg_store: KGStoreProtocol,
    context: str,
) -> str:
    lines: list[str] = []
    for caderno in _cadernos_from_context(context):
        lines.append(f"- {caderno}")
        scope = _compact_scope(kg_store.get_caderno_scope(caderno))
        if scope:
            lines.append(f"  Escopo: {scope}")
        components = kg_store.list_components(caderno)
        if components:
            lines.append(f"  componentes_associados={', '.join(components)}")
    return "\n".join(lines)


def _cadernos_from_context(context: str) -> list[str]:
    cadernos: list[str] = []
    for line in _format_caderno_context(context).splitlines():
        caderno = line.removeprefix("- ").strip()
        if caderno:
            cadernos.append(caderno)
    return cadernos


def _filter_caderno_context(context: str, excluded_cadernos: set[str]) -> str:
    cadernos = [
        caderno
        for caderno in _cadernos_from_context(context)
        if caderno not in excluded_cadernos
    ]
    return "\n".join(f"- {caderno}" for caderno in cadernos)


def _dedupe_service_candidates(
    candidates: list[ServiceCandidate],
    *,
    branch_order_by_code: dict[str, int] | None = None,
) -> list[ServiceCandidate]:
    branch_order_by_code = branch_order_by_code or {}
    by_code: dict[str, ServiceCandidate] = {}
    for candidate in candidates:
        current = by_code.get(candidate.codigo_sinapi)
        if current is None:
            by_code[candidate.codigo_sinapi] = candidate
            continue
        current_order = branch_order_by_code.get(current.codigo_sinapi, 0)
        candidate_order = branch_order_by_code.get(candidate.codigo_sinapi, 0)
        if candidate.score > current.score or (
            candidate.score == current.score and candidate_order < current_order
        ):
            by_code[candidate.codigo_sinapi] = candidate
    return sorted(
        by_code.values(),
        key=lambda item: (
            -item.score,
            -len(item.matched_attributes),
            branch_order_by_code.get(item.codigo_sinapi, 0),
            item.codigo_sinapi,
            item.descricao,
        ),
    )


def _candidate_subitems_text(candidate: ServiceCandidate) -> str:
    if not candidate.composition_items:
        return "  Subitens da composição: nenhum subitem disponível"
    lines = ["  Subitens da composição:"]
    for item in candidate.composition_items:
        lines.append(f"  - {item}")
    return "\n".join(lines)


def _service_candidate_prompt_payload(candidate: ServiceCandidate) -> dict[str, Any]:
    return {
        "code": candidate.codigo_sinapi,
        "description": candidate.descricao,
        "classe_sinapi": None,
        "grupo_funcional_id": candidate.grupo_funcional_id,
        "grupo_funcional_label": candidate.grupo_funcional_label,
        "caderno": candidate.caderno,
        "componente": candidate.componente,
        "normalized_component": None,
        "score": candidate.score,
        "attributes": candidate.attributes,
        "matched_attributes": candidate.matched_attributes,
        "composition_items": candidate.composition_items,
    }


@retrieval_stage("prepare_component_alternatives")
def _component_entries_for_functional_groups(
    kg_store: KGStoreProtocol,
    functional_groups: list[FunctionalGroupCandidate],
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for group in functional_groups:
        for entry in kg_store.component_entries_by_functional_group(group.grupo_funcional_id):
            caderno = entry["caderno"]
            componente = entry["componente"]
            group_id = entry.get("grupo_funcional_id") or group.grupo_funcional_id
            signature = (caderno, componente, group_id)
            if signature in seen:
                continue
            seen.add(signature)
            entries.append(
                {
                    "classe": entry.get("classe") or group.classe,
                    "grupo_funcional_id": group_id,
                    "grupo_funcional_label": (
                        entry.get("grupo_funcional_label")
                        or group.grupo_funcional_label
                        or ""
                    ),
                    "caderno": caderno,
                    "componente": componente,
                    **_component_catalog_context(
                        kg_store, caderno, componente, group_id,
                    ),
                }
            )
    return sorted(
        entries,
        key=lambda item: (
            item["classe"],
            item["grupo_funcional_id"],
            item["caderno"],
            item["componente"],
        ),
    )


@retrieval_stage("prepare_caderno_alternatives")
def _caderno_entries_for_functional_groups(
    kg_store: KGStoreProtocol,
    functional_groups: list[FunctionalGroupCandidate],
) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for group in functional_groups:
        for entry in kg_store.component_entries_by_functional_group(group.grupo_funcional_id):
            if entry.get("classe") and entry["classe"] != group.classe:
                continue
            caderno = entry["caderno"]
            group_id = entry.get("grupo_funcional_id") or group.grupo_funcional_id
            signature = (caderno, group_id)
            if signature in seen:
                continue
            seen.add(signature)
            entries.append(
                {
                    "classe": entry.get("classe") or group.classe,
                    "grupo_funcional_id": group_id,
                    "grupo_funcional_label": (
                        entry.get("grupo_funcional_label")
                        or group.grupo_funcional_label
                        or ""
                    ),
                    "caderno": caderno,
                }
            )
    return sorted(
        entries,
        key=lambda item: (item["classe"], item["grupo_funcional_id"], item["caderno"]),
    )


def _format_caderno_entries_with_scopes(
    kg_store: KGStoreProtocol,
    entries: list[dict[str, str]],
) -> str:
    lines: list[str] = []
    components_by_group: dict[str, list[dict[str, str]]] = {}
    for index, entry in enumerate(entries, start=1):
        group_id = entry["grupo_funcional_id"]
        lines.append(f"Entrada {index}:")
        lines.append(json.dumps({
            "caderno": entry["caderno"],
            "classe": entry["classe"],
            "grupo_funcional_id": entry["grupo_funcional_id"],
            "grupo_funcional_label": entry.get("grupo_funcional_label") or "",
        }, ensure_ascii=False))
        scope = _compact_scope(kg_store.get_caderno_scope(entry["caderno"]))
        if scope:
            lines.append(f"  Escopo: {scope}")
        if group_id not in components_by_group:
            components_by_group[group_id] = kg_store.component_entries_by_functional_group(group_id)
        components = sorted({
            row["componente"]
            for row in components_by_group[group_id]
            if row["classe"] == entry["classe"] and row["caderno"] == entry["caderno"]
        })
        if components:
            lines.append(f"  componentes_associados={', '.join(components)}")
    return "\n".join(lines)


def _filter_caderno_result_by_entries(
    result: CadernoClassificationResult | None,
    *,
    allowed_entries: list[dict[str, str]],
    top_k: int | None = None,
) -> CadernoClassificationResult:
    allowed_by_signature: dict[tuple[str, str], dict[str, str]] = {}
    allowed_by_caderno: dict[str, dict[str, str]] = {}
    duplicate_cadernos: set[str] = set()
    for entry in allowed_entries:
        caderno = entry["caderno"]
        group_id = entry.get("grupo_funcional_id") or ""
        allowed_by_signature[(caderno, group_id)] = entry
        if caderno in allowed_by_caderno:
            duplicate_cadernos.add(caderno)
        else:
            allowed_by_caderno[caderno] = entry

    selected: list[CadernoClassification] = []
    seen: set[tuple[str, str]] = set()
    audit = ValidationAudit("_filter_caderno_result_by_entries", result)
    raw = result.items if result else []
    for position, item in enumerate(raw):
        caderno = item.caderno.strip()
        group_id = (item.grupo_funcional_id or "").strip()
        entry = allowed_by_signature.get((caderno, group_id))
        if entry is None and caderno not in duplicate_cadernos:
            entry = allowed_by_caderno.get(caderno)
        if entry is None:
            audit.item(item, position, "rejected", "caderno_e_grupo_sem_associacao_admissivel")
            continue
        signature = (entry["caderno"], entry.get("grupo_funcional_id") or "")
        if signature in seen:
            audit.item(item, position, "deduplicated", "caderno_e_grupo_ja_aceitos")
            continue
        seen.add(signature)
        selected.append(
            CadernoClassification(
                caderno=entry["caderno"],
                classe=entry.get("classe") or item.classe,
                grupo_funcional_id=entry.get("grupo_funcional_id") or item.grupo_funcional_id,
                grupo_funcional_label=(
                    entry.get("grupo_funcional_label")
                    or item.grupo_funcional_label
                    or None
                ),
                trecho=item.trecho,
                rationale=item.rationale,
            )
        )
        audit.accept(item, position, selected[-1], len(selected) - 1)
        if top_k is not None and len(selected) >= top_k:
            audit.limit(raw, position)
            break
    return audit.finish(
        CadernoClassificationResult(items=selected),
        offered=allowed_entries, indicated=raw, accepted=selected,
        fields=("caderno", "grupo_funcional_id"),
    )


def _format_class_component_entries(entries: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for entry in entries:
        group_id = entry.get("grupo_funcional_id")
        group_label = entry.get("grupo_funcional_label")
        payload = {
            "caderno": entry["caderno"],
            "componente": entry["componente"],
        }
        if group_id:
            payload["grupo_funcional_id"] = group_id
            if group_label:
                payload["grupo_funcional_label"] = group_label
        if entry.get('exemplos_servico'):
            payload['exemplos_servico'] = entry['exemplos_servico']
        if entry.get('catalogo_tipos'):
            payload['catalogo_tipos'] = entry['catalogo_tipos']
        lines.append(json.dumps(payload, ensure_ascii=False))
    return "\n".join(lines)


def _infer_retry_search_attrs(product_text: str) -> dict[str, str]:
    text = product_text or ""
    attrs: dict[str, str] = {}

    section_match = re.search(
        r"(\d+(?:[,.]\d+)?)\s*mm\s*[²2]\b",
        text,
        flags=re.IGNORECASE,
    )
    if section_match:
        raw = section_match.group(1).replace(".", ",")
        attrs["SECAO_NOMINAL"] = f"{raw} MM²"
        attrs["SECAO"] = f"{raw} MM"

    voltage_match = re.search(
        r"(\d+(?:[,.]\d+)?)\s*/\s*(\d+(?:[,.]\d+)?)\s*k\s*v",
        text,
        flags=re.IGNORECASE,
    )
    if voltage_match:
        first = voltage_match.group(1).replace(".", ",")
        second = voltage_match.group(2).replace(".", ",")
        if "," not in second:
            second = f"{second},0"
        attrs["TENSAO_NOMINAL"] = f"{first}/{second} KV"
    elif re.search(r"450\s*/\s*750\s*v", text, flags=re.IGNORECASE):
        attrs["TENSAO_NOMINAL"] = "450/750 V"

    return attrs


def _classification_context_for_classes(
    kg_store: KGStoreProtocol,
    class_codes: list[str],
) -> str:
    lines: list[str] = []
    seen: set[str] = set()
    for code in class_codes:
        context = kg_store.classification_context_by_sinapi_class(code)
        for line in context.splitlines():
            line = line.strip()
            if not line or line in seen:
                continue
            seen.add(line)
            lines.append(line)
    return _format_caderno_context(
        "\n".join(lines) if lines else kg_store.classification_context()
    )


def build_store(
    *,
    kg_backend: str,
    kg_path: str | Path = DEFAULT_KG_PATH,
    graphdb_endpoint: str = DEFAULT_GRAPHDB_QUERY_ENDPOINT,
) -> KGStoreProtocol:
    if kg_backend == "local":
        return KGStore(kg_path)
    if kg_backend == "graphdb":
        return GraphDBKGStore(graphdb_endpoint)
    raise ValueError(f"Backend KG inválido: {kg_backend}")


@retrieval_stage("classification_caderno")
def classify_cadernos(
    text: str,
    *,
    model_key: str,
    kg_store: KGStoreProtocol,
    context: str | None = None,
    sinapi_class_codes: list[str] | None = None,
    chunk_text: str | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    resolution_feedback: str | None = None,
    excluded_cadernos: set[str] | None = None,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
) -> CadernoClassificationResult:
    caderno_context = _filter_caderno_context(
        context or kg_store.classification_context(),
        excluded_cadernos or set(),
    )
    available_cadernos = _cadernos_from_context(caderno_context)
    caderno_context = _format_caderno_context_with_scopes(kg_store, caderno_context)
    prompt = CADERNO_CLASSIFICATION_PROMPT.format(
        context=caderno_context,
        text=text,
    )
    prompt = _append_resolution_feedback(prompt, resolution_feedback)
    llm = get_llm(
        model_key,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
    )
    structured_llm = structured_with_diagnostics(llm, closed_selection_schema(
        CadernoClassificationResult, CadernoClassification, caderno=available_cadernos,
    ))
    metadata = {"sinapi_class_codes": ",".join(sinapi_class_codes or [])}
    langfuse_config = _langfuse_config(
        enabled=langfuse_enabled,
        step="classification_caderno",
        model_key=model_key,
        metadata=metadata,
        token_usage_collector=token_usage_collector,
    )
    result = _invoke_structured(
        structured_llm,
        prompt,
        config=langfuse_config,
        step="classification_caderno",
        metadata=metadata,
        token_usage_collector=token_usage_collector,
        trace_recorder=trace_recorder,
    )
    functional = CadernoClassificationResult(items=result.items if result else [])
    audit = ValidationAudit("classify_cadernos", result)
    return audit.finish(functional, offered=[{"caderno": value} for value in available_cadernos],
                        indicated=functional.items, accepted=functional.items, fields=("caderno",))


@retrieval_stage("classification_sinapi_class")
def classify_sinapi_classes(
    text: str,
    *,
    model_key: str,
    kg_store: KGStoreProtocol,
    allowed_sinapi_classes: list[str] | None = None,
    chunk_text: str | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
) -> SinapiClassClassificationResult:
    available_classes = kg_store.list_sinapi_classes()
    class_context = _normalize_allowed_sinapi_classes(
        allowed_sinapi_classes,
        available_classes,
    )
    catalogue_context = _add_catalogue_components_to_class_context(
        class_context, kg_store.component_entries_by_functional_group(None)
    )
    prompt = SINAPI_CLASSIFICATION_PROMPT.format(
        context=_format_sinapi_class_context(catalogue_context),
        text=text,
    )
    llm = get_llm(
        model_key,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
    )
    structured_llm = structured_with_diagnostics(llm, closed_selection_schema(
        SinapiClassClassificationResult, SinapiClassCandidate, codigo=class_context,
    ))
    metadata = {
        "class_count": len(class_context),
        "class_codes": ",".join(sorted(class_context)),
    }
    langfuse_config = _langfuse_config(
        enabled=langfuse_enabled,
        step="classification_sinapi_class",
        model_key=model_key,
        metadata=metadata,
        token_usage_collector=token_usage_collector,
    )
    result = _invoke_structured(
        structured_llm,
        prompt,
        config=langfuse_config,
        step="classification_sinapi_class",
        metadata=metadata,
        token_usage_collector=token_usage_collector,
        trace_recorder=trace_recorder,
    )
    return _filter_sinapi_class_result(
        result,
        allowed_codes=set(class_context),
    )


@retrieval_stage("functional_group_classification")
def classify_functional_groups(
    product: TextualProduct,
    *,
    sinapi_class_codes: list[str],
    model_key: str,
    kg_store: KGStoreProtocol,
    chunk_text: str | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
    functional_group_top_k: int | None = DEFAULT_FUNCTIONAL_GROUP_TOP_K,
) -> FunctionalGroupClassificationResult:
    available_groups = _functional_groups_for_classes(kg_store, sinapi_class_codes)
    if not available_groups:
        if trace_recorder is not None:
            trace_recorder.not_executed("functional_group_classification", "sem_grupos_disponiveis")
        result = FunctionalGroupClassificationResult(groups=[], group=None)
        result._decision_audit = skipped("sem_grupos_disponiveis")
        return result

    prompt = FUNCTIONAL_GROUP_CLASSIFICATION_PROMPT.format(
        context=_format_functional_group_context(available_groups),
        text=product.product_text,
    )
    llm = get_llm(
        model_key,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
    )
    structured_llm = structured_with_diagnostics(llm, closed_selection_schema(
        FunctionalGroupClassificationResult,
        FunctionalGroupCandidate,
        classe=(entry["classe"] for entry in available_groups),
        grupo_funcional_id=(entry["grupo_funcional_id"] for entry in available_groups),
    ))
    metadata = {
        "class_codes": ",".join(sinapi_class_codes),
        "group_count": len(available_groups),
        "functional_group_top_k": functional_group_top_k,
        "product_text": product.product_text,
    }
    langfuse_config = _langfuse_config(
        enabled=langfuse_enabled,
        step="functional_group_classification",
        model_key=model_key,
        metadata=metadata,
        token_usage_collector=token_usage_collector,
    )
    result = _invoke_structured(
        structured_llm,
        prompt,
        config=langfuse_config,
        step="functional_group_classification",
        metadata=metadata,
        token_usage_collector=token_usage_collector,
        trace_recorder=trace_recorder,
    )
    return _merge_functional_group_results(
        result,
        allowed_groups=available_groups,
        top_k=functional_group_top_k,
    )


@retrieval_stage("caderno_classification_by_functional_group")
def classify_cadernos_by_functional_group(
    product: TextualProduct,
    *,
    caderno_entries: list[dict[str, str]],
    model_key: str,
    kg_store: KGStoreProtocol,
    chunk_text: str | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
    caderno_top_k: int | None = DEFAULT_CADERNO_TOP_K,
) -> CadernoClassificationResult:
    if not caderno_entries:
        if trace_recorder is not None:
            trace_recorder.not_executed("caderno_classification_by_functional_group", "sem_cadernos_disponiveis")
        result = CadernoClassificationResult(items=[])
        result._decision_audit = skipped("sem_cadernos_disponiveis")
        return result

    prompt = CADERNO_CLASSIFICATION_PROMPT.format(
        context=_format_caderno_entries_with_scopes(kg_store, caderno_entries),
        text=product.product_text,
    )
    llm = get_llm(
        model_key,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
    )
    structured_llm = structured_with_diagnostics(llm, closed_selection_schema(
        CadernoClassificationResult,
        CadernoClassification,
        caderno=(entry["caderno"] for entry in caderno_entries),
        classe=(entry["classe"] for entry in caderno_entries),
        grupo_funcional_id=(entry["grupo_funcional_id"] for entry in caderno_entries),
    ))
    metadata = {
        "product_text": product.product_text,
        "caderno_count": len(caderno_entries),
        "caderno_top_k": caderno_top_k,
        "grupo_funcional_ids": ",".join(
            sorted({entry.get("grupo_funcional_id") or "" for entry in caderno_entries})
        ),
    }
    langfuse_config = _langfuse_config(
        enabled=langfuse_enabled,
        step="caderno_classification_by_functional_group",
        model_key=model_key,
        metadata=metadata,
        token_usage_collector=token_usage_collector,
    )
    result = _invoke_structured(
        structured_llm,
        prompt,
        config=langfuse_config,
        step="caderno_classification_by_functional_group",
        metadata=metadata,
        token_usage_collector=token_usage_collector,
        trace_recorder=trace_recorder,
    )
    return _filter_caderno_result_by_entries(
        result,
        allowed_entries=caderno_entries,
        top_k=caderno_top_k,
    )


@retrieval_stage("component_resolution")
def resolve_product_component(
    product: TextualProduct,
    caderno: str,
    classified_excerpt: str,
    *,
    model_key: str,
    kg_store: KGStoreProtocol,
    chunk_text: str | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    resolution_feedback: str | None = None,
    excluded_components: set[str] | None = None,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
) -> ComponentResolutionResult:
    excluded_components = excluded_components or set()
    components = [
        component
        for component in kg_store.list_components(caderno)
        if component not in excluded_components
    ]
    prompt = COMPONENT_RESOLUTION_PROMPT.format(
        caderno=caderno,
        product_text=product.product_text,
        classified_excerpt=classified_excerpt,
        components=_build_filtered_component_list_reference(
            kg_store,
            caderno,
            components,
        ),
    )
    prompt = _append_resolution_feedback(prompt, resolution_feedback)
    llm = get_llm(
        model_key=model_key,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
    )
    structured_llm = structured_with_diagnostics(llm, closed_selection_schema(
        ComponentResolutionResult, ComponentResolutionCandidate, componente=components,
    ))
    metadata = {"caderno": caderno, "product_text": product.product_text}
    langfuse_config = _langfuse_config(
        enabled=langfuse_enabled,
        step="component_resolution",
        model_key=model_key,
        metadata=metadata,
        token_usage_collector=token_usage_collector,
    )
    result = _invoke_structured(
        structured_llm,
        prompt,
        config=langfuse_config,
        step="component_resolution",
        metadata=metadata,
        token_usage_collector=token_usage_collector,
        trace_recorder=trace_recorder,
    )
    functional = ComponentResolutionResult(component_candidates=result.component_candidates if result else [])
    audit = ValidationAudit("resolve_product_component", result)
    return audit.finish(functional, offered=[{"componente": value} for value in components],
                        indicated=functional.component_candidates, accepted=functional.component_candidates,
                        fields=("componente",))


@retrieval_stage("component_resolution_by_caderno")
def resolve_product_components_by_caderno(
    product: TextualProduct,
    *,
    classe_codigo: str,
    component_entries: list[dict[str, str]],
    model_key: str,
    chunk_text: str | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
) -> ClassComponentResolutionResult:
    prompt = CLASS_COMPONENT_RESOLUTION_PROMPT.format(
        classe_codigo=classe_codigo,
        product_text=product.product_text,
        components=_format_class_component_entries(component_entries),
    )
    llm = get_llm(
        model_key=model_key,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
    )
    structured_llm = structured_with_diagnostics(llm, closed_selection_schema(
        ClassComponentResolutionResult,
        ClassComponentResolutionCandidate,
        caderno=(entry["caderno"] for entry in component_entries),
        componente=(entry["componente"] for entry in component_entries),
        grupo_funcional_id=(entry.get("grupo_funcional_id") or "" for entry in component_entries),
    ))
    metadata = {
        "classe_codigo": classe_codigo,
        "product_text": product.product_text,
        "component_entry_count": len(component_entries),
    }
    langfuse_config = _langfuse_config(
        enabled=langfuse_enabled,
        step="component_resolution_by_caderno",
        model_key=model_key,
        metadata=metadata,
        token_usage_collector=token_usage_collector,
    )
    result = _invoke_structured(
        structured_llm,
        prompt,
        config=langfuse_config,
        step="component_resolution_by_caderno",
        metadata=metadata,
        token_usage_collector=token_usage_collector,
        trace_recorder=trace_recorder,
    )
    return result or ClassComponentResolutionResult(component_candidates=[])


def _validated_attributes(result: AttributeResolutionResult | None,
                          combinations: list[dict[str, str]]) -> AttributeResolutionResult:
    if result is None:
        return AttributeResolutionResult()

    audit = ValidationAudit("_validated_attributes", result)
    proposed: dict[str, set[str]] = {}
    origins: dict[tuple[str, str], tuple[int, ResolvedAttribute]] = {}
    for position, attribute in enumerate(result.attributes):
        name, value = attribute.name, attribute.value
        if value is not None and any(row.get(name) == value for row in combinations):
            proposed.setdefault(name, set()).add(value)
            if (name, value) in origins:
                audit.item(attribute, position, "deduplicated", "par_atributo_valor_duplicado")
            else:
                origins[name, value] = position, attribute
        elif value is None:
            explicit_null = "value" in attribute.model_fields_set
            audit.item(attribute, position, "null" if explicit_null else "omitted",
                       "valor_nulo_explicito" if explicit_null else "campo_valor_omitido")
        else:
            audit.item(attribute, position, "rejected", "par_atributo_valor_inadmissivel")
    unique = {name: next(iter(values)) for name, values in proposed.items() if len(values) == 1}
    if not any(all(row.get(name) == value for name, value in unique.items()) for row in combinations):
        unique.clear()
    accepted = [ResolvedAttribute(name=name, value=value) for name, value in unique.items()]
    result_positions = {attribute.name: i for i, attribute in enumerate(accepted)}
    for (name, value), (position, original) in origins.items():
        if name in unique:
            result_position = result_positions[name]
            audit.accept(original, position, accepted[result_position], result_position)
        else:
            reason = "valores_divergentes_para_o_atributo" if len(proposed[name]) > 1 else "combinacao_incompativel"
            audit.item(original, position, "rejected", reason)
    audit.operations.sort(key=lambda item: item["original_position"])
    names = dict.fromkeys(name for row in combinations for name in row)
    indicated_names = {attribute.name for attribute in result.attributes}
    audit.record["functional_status"] = (
        "accepted" if accepted else "no_attribute_admitted" if result.attributes else "empty_selection"
    )
    audit.record["attributes"] = {
        "omitted": [name for name in names if name not in indicated_names],
        "offered": {name: list(dict.fromkeys(row[name] for row in combinations if name in row)) for name in names},
        "indicated": [attribute.model_dump(exclude_unset=True) for attribute in result.attributes],
        "accepted": unique,
    }
    evidence = audit.record.get("diagnostic")
    if isinstance(evidence, dict) and isinstance(evidence.get("indicacoes"), list):
        references = {
            (item.get("atributo"), item.get("valor")) for item in evidence["indicacoes"]
            if isinstance(item, dict) and isinstance(item.get("atributo"), str)
            and isinstance(item.get("valor"), (str, type(None)))
        }
        attributes = {(item.name, item.value) for item in result.attributes}
        for pair in sorted(attributes ^ references, key=str):
            audit.record.setdefault("diagnostic_issues", []).append({
                "reason": "indicacao_sem_evidencia_diagnostica" if pair in attributes else "evidencia_sem_indicacao",
                "reference": pair,
            })
    return audit.finish(AttributeResolutionResult(attributes=accepted, rationale=result.rationale))


@retrieval_stage("attribute_resolution")
def resolve_product_attributes(
    product: TextualProduct,
    caderno: str,
    componente: str,
    classified_excerpt: str,
    *,
    model_key: str,
    kg_store: KGStoreProtocol,
    chunk_text: str | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    resolution_feedback: str | None = None,
    excluded_combinations: list[dict[str, str]] | None = None,
    functional_group_id: str | None = None,
    validate_catalog: bool = False,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
) -> AttributeResolutionResult:
    group_filter = {"functional_group_id": functional_group_id} if functional_group_id else {}
    retrieved_combinations = kg_store.get_component_attribute_combinations(caderno, componente, **group_filter)
    combinations = _exclude_attribute_combinations(retrieved_combinations, excluded_combinations)
    reference = _build_component_reference(
        componente,
        combinations,
    )
    with audit_scope(use="attribute_prompt_example"):
        example = _build_attribute_resolution_example(
            kg_store=kg_store,
            caderno=caderno,
            componente=componente,
            combinations=combinations,
            **group_filter,
        )
    retrieval = RETRIEVAL_AUDIT.get()
    if retrieval is not None:
        retrieval.emit("attribute_prompt_inputs", caderno=caderno, normalized_component=componente,
                       group_id=functional_group_id, combinations_before_exclusions=retrieved_combinations,
                       excluded_combinations=excluded_combinations, offered_combinations=combinations,
                       reference=reference, example=example)
    prompt = ATTRIBUTE_RESOLUTION_PROMPT.format(
        caderno=caderno,
        componente=componente,
        product_text=product.product_text,
        reference=reference,
        example=example,
    )
    prompt = _append_resolution_feedback(prompt, resolution_feedback)
    llm = get_llm(
        model_key=model_key,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
    )
    # The frozen standalone attribute experiments use the unvalidated resolver.
    structured_llm = (
        structured_with_diagnostics(llm, AttributeResolutionResult, attributes=True)
        if validate_catalog else llm.with_structured_output(AttributeResolutionResult)
    )
    metadata = {
        "caderno": caderno,
        "componente": componente,
        "product_text": product.product_text,
    }
    if functional_group_id:
        metadata["grupo_funcional_id"] = functional_group_id
    langfuse_config = _langfuse_config(
        enabled=langfuse_enabled,
        step="attribute_resolution",
        model_key=model_key,
        metadata=metadata,
        token_usage_collector=token_usage_collector,
    )
    result = _invoke_structured(
        structured_llm,
        prompt,
        config=langfuse_config,
        step="attribute_resolution",
        metadata=metadata,
        token_usage_collector=token_usage_collector,
        trace_recorder=trace_recorder,
        diagnostics_enabled=validate_catalog,
    )
    if not validate_catalog:
        return result or AttributeResolutionResult()
    validated = _validated_attributes(result, combinations)
    if trace_recorder is not None:
        trace_recorder.steps[-1]["catalog_validated_output"] = validated.model_dump()
    return validated


def resolve_product(
    product: TextualProduct,
    caderno: str,
    classified_excerpt: str,
    *,
    model_key: str,
    kg_store: KGStoreProtocol,
    chunk_text: str | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    resolution_feedback: str | None = None,
    excluded_combinations_by_component: dict[str, list[dict[str, str]]] | None = None,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
) -> ProductResolutionResult:
    component_result = resolve_product_component(
        product,
        caderno,
        classified_excerpt,
        model_key=model_key,
        kg_store=kg_store,
        chunk_text=chunk_text,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
        langfuse_enabled=langfuse_enabled,
        token_usage_collector=token_usage_collector,
        trace_recorder=trace_recorder,
    )
    return resolve_product_attributes_for_components(
        product,
        caderno,
        classified_excerpt,
        component_result=component_result,
        model_key=model_key,
        kg_store=kg_store,
        chunk_text=chunk_text,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
        langfuse_enabled=langfuse_enabled,
        resolution_feedback=resolution_feedback,
        excluded_combinations_by_component=excluded_combinations_by_component,
        token_usage_collector=token_usage_collector,
        trace_recorder=trace_recorder,
    )


def resolve_product_attributes_for_components(
    product: TextualProduct,
    caderno: str,
    classified_excerpt: str,
    *,
    component_result: ComponentResolutionResult,
    model_key: str,
    kg_store: KGStoreProtocol,
    chunk_text: str | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    resolution_feedback: str | None = None,
    excluded_combinations_by_component: dict[str, list[dict[str, str]]] | None = None,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
) -> ProductResolutionResult:
    component_candidates: list[ComponentAttributeCandidate] = []
    for component_candidate in component_result.component_candidates:
        attribute_result = resolve_product_attributes(
            product,
            caderno,
            component_candidate.componente,
            classified_excerpt,
            model_key=model_key,
            kg_store=kg_store,
            chunk_text=chunk_text,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            resolution_feedback=resolution_feedback,
            excluded_combinations=(
                excluded_combinations_by_component or {}
            ).get(component_candidate.componente),
            token_usage_collector=token_usage_collector,
            trace_recorder=trace_recorder,
        )
        component_candidates.append(
            ComponentAttributeCandidate(
                componente=component_candidate.componente,
                attributes=attribute_result.attributes,
                rationale=attribute_result.rationale or component_candidate.rationale,
            )
        )
    return ProductResolutionResult(
        component_candidates=component_candidates,
    )


def disambiguate_kg(
    classification: Classification,
    extracted_attrs: dict[str, Any],
    candidates: list[ServiceCandidate],
    *,
    model_key: str,
    chunk_text: str | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    disambiguation_top_k: int = 1,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
) -> DisambiguationResult:
    disambiguation_top_k = max(1, int(disambiguation_top_k))
    candidates_str = format_disambiguation_candidates(
        [_service_candidate_prompt_payload(candidate) for candidate in candidates]
    )
    attrs_str = "\n".join(
        f"  {key.upper()}: {value}" for key, value in extracted_attrs.items() if value
    )
    prompt = f"""Você é um assistente técnico de construção civil.

Tarefa: escolher no máximo {disambiguation_top_k} Serviço(s) SINAPI compatível(is) com o item identificado.

Texto do chunk:
{classification.trecho}

Item identificado:
- CADERNO: {classification.caderno}
- COMPONENTE: {classification.componente}
{attrs_str}

Candidatos do grafo:
{candidates_str}

REGRAS
{format_disambiguation_rules(disambiguation_top_k)}

{DISAMBIGUATION_RESPONSE_INSTRUCTIONS}
"""
    llm = get_llm(
        model_key,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
    )
    structured_llm = structured_with_diagnostics(llm, closed_selection_schema(
        _disambiguation_result_model(disambiguation_top_k), DisambiguationCandidate,
        code=(candidate.codigo_sinapi for candidate in candidates),
    ))
    metadata = {
        "caderno": classification.caderno,
        "componente": classification.componente,
        "candidate_count": len(candidates),
        "disambiguation_top_k": disambiguation_top_k,
    }
    langfuse_config = _langfuse_config(
        enabled=langfuse_enabled,
        step="disambiguation",
        model_key=model_key,
        metadata=metadata,
        token_usage_collector=token_usage_collector,
    )
    result = _invoke_structured(
        structured_llm,
        prompt,
        config=langfuse_config,
        step="disambiguation",
        metadata=metadata,
        token_usage_collector=token_usage_collector,
        trace_recorder=trace_recorder,
    )
    return _coerce_disambiguation_result(
        result,
        disambiguation_top_k=disambiguation_top_k,
    )


@retrieval_stage("global_disambiguation")
def disambiguate_global_kg(
    *,
    product: TextualProduct,
    caderno_branches: list[dict[str, Any]],
    candidates: list[ServiceCandidate],
    model_key: str,
    chunk_text: str | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    disambiguation_top_k: int = 1,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
) -> DisambiguationResult:
    disambiguation_top_k = max(1, int(disambiguation_top_k))
    payload = [_service_candidate_prompt_payload(candidate) for candidate in candidates]
    candidates_str = format_disambiguation_candidates(payload)
    retrieval = RETRIEVAL_AUDIT.get()
    if retrieval is not None:
        retrieval.emit("final_model_candidates", occurrences=[retrieval.occurrence(candidate) for candidate in candidates],
                       rendered_candidates=candidates_str, limit=disambiguation_top_k)

    branch_lines: list[str] = []
    for branch in caderno_branches:
        branch_lines.append(f"- Caderno: {branch.get('caderno')}")
        for component_branch in branch.get("component_branches") or []:
            branch_lines.append(
                "  - "
                f"Componente: {component_branch.get('componente')} | "
                f"atributos: {component_branch.get('attributes') or {}}"
            )
    branches_str = "\n".join(branch_lines) if branch_lines else "Nenhuma branch disponível."

    prompt = f"""Você é um assistente técnico de construção civil.

Tarefa: escolher no máximo {disambiguation_top_k} Serviço(s) SINAPI mais compatível(is) com o texto do chunk entre candidatos de múltiplos cadernos e componentes.

Texto do chunk:
{product.product_text}

Branches analisadas:
{branches_str}

Candidatos do grafo:
{candidates_str}

REGRAS
{format_disambiguation_rules(disambiguation_top_k)}

Contexto específico do Chain KG:
- Use as branches analisadas como evidência disponível adicional.
{DISAMBIGUATION_COMPATIBILITY_CHECKS}

{DISAMBIGUATION_RESPONSE_INSTRUCTIONS}
"""
    llm = get_llm(
        model_key,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
    )
    structured_llm = structured_with_diagnostics(llm, closed_selection_schema(
        _disambiguation_result_model(disambiguation_top_k), DisambiguationCandidate,
        code=(candidate.codigo_sinapi for candidate in candidates),
    ))
    metadata = {
        "product_text": product.product_text,
        "candidate_count": len(candidates),
        "caderno_branch_count": len(caderno_branches),
        "disambiguation_top_k": disambiguation_top_k,
    }
    langfuse_config = _langfuse_config(
        enabled=langfuse_enabled,
        step="global_disambiguation",
        model_key=model_key,
        metadata=metadata,
        token_usage_collector=token_usage_collector,
    )
    result = _invoke_structured(
        structured_llm,
        prompt,
        config=langfuse_config,
        step="global_disambiguation",
        metadata=metadata,
        token_usage_collector=token_usage_collector,
        trace_recorder=trace_recorder,
    )
    return _coerce_disambiguation_result(
        result,
        disambiguation_top_k=disambiguation_top_k,
    )


def disambiguate_by_candidate_rank(
    candidates: list[ServiceCandidate],
    *,
    limit: int = 1,
) -> DisambiguationResult:
    """Select final services directly from the current candidate ranking."""
    return DisambiguationResult(
        candidates=[
            DisambiguationCandidate(
                code=candidate.codigo_sinapi,
                description=candidate.descricao,
                justification="Selected by candidate ranking without LLM disambiguation.",
            )
            for candidate in candidates[:limit]
        ]
    )


def _run_pipeline_branching(
    *,
    text: str,
    products: list[TextualProduct],
    kg_store: KGStoreProtocol,
    available_class_codes: set[str],
    allowed_sinapi_classes: list[str] | None,
    model_key: str,
    limit_candidates: int,
    component_top_k: int | None,
    temperature: float,
    reasoning_effort: str | None,
    langfuse_enabled: bool,
    disambiguation_mode: str,
    disambiguation_top_k: int,
    token_usage_collector: TokenUsageCollector | None,
    trace_recorder: LocalTraceRecorder | None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    product_counter = 0

    for product in products:
        product_classification_text = product.product_text
        sinapi_class_result = classify_sinapi_classes(
            product_classification_text,
            model_key=model_key,
            kg_store=kg_store,
            allowed_sinapi_classes=allowed_sinapi_classes,
            chunk_text=text,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            token_usage_collector=token_usage_collector,
            trace_recorder=trace_recorder,
        )
        sinapi_class_codes: list[str] = []
        for candidate in sinapi_class_result.classes:
            code = candidate.codigo.strip().upper()
            if code and code in available_class_codes and code not in sinapi_class_codes:
                sinapi_class_codes.append(code)
        if not sinapi_class_codes:
            continue

        caderno_context = _classification_context_for_classes(
            kg_store,
            sinapi_class_codes,
        )
        caderno_result = classify_cadernos(
            product_classification_text,
            model_key=model_key,
            kg_store=kg_store,
            context=caderno_context,
            sinapi_class_codes=sinapi_class_codes,
            chunk_text=text,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            token_usage_collector=token_usage_collector,
            trace_recorder=trace_recorder,
        )

        valid_cadernos = set(_cadernos_from_context(caderno_context))
        caderno_items: list[CadernoClassification] = []
        seen_cadernos: set[str] = set()
        for item in caderno_result.items:
            if item.caderno not in valid_cadernos or item.caderno in seen_cadernos:
                continue
            seen_cadernos.add(item.caderno)
            caderno_items.append(item)
        if not caderno_items:
            continue

        caderno_branches: list[dict[str, Any]] = []
        global_candidates: list[ServiceCandidate] = []
        candidate_branch_by_code: dict[str, dict[str, Any]] = {}
        candidate_branch_score_by_code: dict[str, int] = {}
        candidate_branch_order_by_code: dict[str, int] = {}

        for caderno_item in caderno_items:
            component_result = resolve_product_component(
                product,
                caderno_item.caderno,
                caderno_item.trecho,
                model_key=model_key,
                kg_store=kg_store,
                chunk_text=text,
                temperature=temperature,
                reasoning_effort=reasoning_effort,
                langfuse_enabled=langfuse_enabled,
                token_usage_collector=token_usage_collector,
                trace_recorder=trace_recorder,
            )
            resolution = resolve_product_attributes_for_components(
                product,
                caderno_item.caderno,
                caderno_item.trecho,
                component_result=ComponentResolutionResult(
                    component_candidates=component_result.component_candidates[
                        :component_top_k
                    ],
                ),
                model_key=model_key,
                kg_store=kg_store,
                chunk_text=text,
                temperature=temperature,
                reasoning_effort=reasoning_effort,
                langfuse_enabled=langfuse_enabled,
                token_usage_collector=token_usage_collector,
                trace_recorder=trace_recorder,
            )

            component_branches: list[dict[str, Any]] = []
            for component_order, component_candidate in enumerate(
                resolution.component_candidates
            ):
                attrs = {
                    attr.name: attr.value
                    for attr in component_candidate.attributes
                    if attr.value not in (None, "", "n/a")
                }
                with _capture_retrieval_queries(kg_store) as sparql_queries:
                    expanded_components = kg_store.original_components_for_normalized(
                        caderno_item.caderno,
                        component_candidate.componente,
                    )
                    candidates: list[ServiceCandidate] = []
                    for original_component in expanded_components:
                        candidates.extend(
                            kg_store.search_services(
                                caderno=caderno_item.caderno,
                                componente=original_component,
                                attributes=attrs,
                                limit=limit_candidates,
                            )
                        )
                candidates = _dedupe_service_candidates(candidates)[:limit_candidates]
                sparql_query = (
                    sparql_queries[-1]
                    if sparql_queries else getattr(kg_store, "last_sparql_query", None)
                )
                branch = {
                    "caderno": caderno_item.caderno,
                    "componente": component_candidate.componente,
                    "normalized_component": component_candidate.componente,
                    "expanded_components": expanded_components,
                    "attributes": attrs,
                    "rationale": component_candidate.rationale,
                    "sparql_query": sparql_query,
                    "sparql_queries": sparql_queries,
                    "candidates": [candidate.model_dump() for candidate in candidates],
                }
                component_branches.append(branch)
                for candidate in candidates:
                    global_candidates.append(candidate)
                    previous_score = candidate_branch_score_by_code.get(
                        candidate.codigo_sinapi,
                        -1,
                    )
                    if candidate.score > previous_score:
                        candidate_branch_score_by_code[candidate.codigo_sinapi] = candidate.score
                        candidate_branch_by_code[candidate.codigo_sinapi] = branch
                    current_order = candidate_branch_order_by_code.get(
                        candidate.codigo_sinapi,
                    )
                    if current_order is None or component_order < current_order:
                        candidate_branch_order_by_code[candidate.codigo_sinapi] = component_order

            caderno_branches.append(
                {
                    "caderno": caderno_item.caderno,
                    "trecho": caderno_item.trecho,
                    "rationale": caderno_item.rationale,
                    "resolution": resolution.model_dump(),
                    "component_branches": component_branches,
                }
            )

        global_candidates = _dedupe_service_candidates(
            global_candidates,
            branch_order_by_code=candidate_branch_order_by_code,
        )[:limit_candidates]
        disambiguation_result = None
        if global_candidates:
            if disambiguation_mode == "rank":
                disambiguation_result = disambiguate_by_candidate_rank(
                    global_candidates,
                    limit=disambiguation_top_k,
                )
            else:
                disambiguation_result = disambiguate_global_kg(
                    product=product,
                    caderno_branches=caderno_branches,
                    candidates=global_candidates,
                    model_key=model_key,
                    chunk_text=text,
                    temperature=temperature,
                    reasoning_effort=reasoning_effort,
                    langfuse_enabled=langfuse_enabled,
                    disambiguation_top_k=disambiguation_top_k,
                    token_usage_collector=token_usage_collector,
                    trace_recorder=trace_recorder,
                )

        selected_codes = [
            candidate.code
            for candidate in (disambiguation_result.candidates if disambiguation_result else [])
        ]
        selected_candidates = [
            candidate
            for candidate in global_candidates
            if candidate.codigo_sinapi in set(selected_codes)
        ]
        if not selected_candidates and global_candidates:
            selected_candidates = [global_candidates[0]]

        selected_component_branches: list[dict[str, Any]] = []
        for candidate in selected_candidates:
            branch = candidate_branch_by_code.get(candidate.codigo_sinapi)
            if branch and branch not in selected_component_branches:
                selected_component_branches.append(branch)

        all_component_branches = [
            branch
            for caderno_branch in caderno_branches
            for branch in caderno_branch.get("component_branches", [])
        ]
        if not selected_component_branches and all_component_branches:
            selected_component_branches = [all_component_branches[0]]

        selected_candidate = selected_candidates[0] if selected_candidates else None
        selected_branch = selected_component_branches[0] if selected_component_branches else {}
        classification = Classification(
            caderno=(
                selected_candidate.caderno
                if selected_candidate is not None
                else str(selected_branch.get("caderno") or "")
            ),
            componente=(
                selected_candidate.componente
                if selected_candidate is not None
                else str(selected_branch.get("componente") or "")
            ),
            trecho=product.product_text,
            rationale=product.rationale,
        )
        extracted_attributes = selected_branch.get("attributes") or {}

        results.append(
            {
                "product_id": f"p{product_counter}",
                "product_text": product.product_text,
                "source_excerpt": product.source_excerpt,
                "sinapi_classification": sinapi_class_result.model_dump(),
                "caderno_candidates": caderno_result.model_dump(),
                "classification": classification.model_dump(),
                "extracted_attributes": extracted_attributes,
                "component_branches": all_component_branches,
                "selected_component_branches": selected_component_branches,
                "caderno_branches": caderno_branches,
                "candidates": [candidate.model_dump() for candidate in global_candidates],
                "disambiguation": (
                    disambiguation_result.model_dump()
                    if disambiguation_result is not None
                    else None
                ),
                "correction": {
                    "enabled": False,
                    "max_retries": 0,
                    "attempts": [],
                },
            }
        )
        product_counter += 1

    return results


_COMPARISON_OPERATORS = re.compile(r"<=|>=|[<>=]")
_OPERATOR_RELATIONS = {
    "<": {-1},
    "<=": {-1, 0},
    "=": {0},
    ">=": {0, 1},
    ">": {1},
}


def _attribute_values_compatible(actual: str, requested: str) -> bool:
    if slugify(actual) != slugify(requested):
        return False

    actual_operators = _COMPARISON_OPERATORS.findall(
        actual.replace("≤", "<=").replace("≥", ">=")
    )
    requested_operators = _COMPARISON_OPERATORS.findall(
        requested.replace("≤", "<=").replace("≥", ">=")
    )
    # Along the same boundaries, an unmarked value can match explicit equality.
    actual_operators = actual_operators or ["="] * len(requested_operators)
    requested_operators = requested_operators or ["="] * len(actual_operators)
    if len(actual_operators) != len(requested_operators):
        return False

    return all(
        _OPERATOR_RELATIONS[left] & _OPERATOR_RELATIONS[right]
        for left, right in zip(actual_operators, requested_operators, strict=True)
    )


def _candidate_attribute_conflicts(
    candidate: ServiceCandidate,
    attributes: dict[str, Any],
    checks: list[dict[str, Any]] | None = None,
) -> dict[str, dict[str, str]]:
    known = {key.upper(): value for key, value in candidate.attributes.items()}
    matched = {key.upper(): value for key, value in candidate.matched_attributes.items()}
    conflicts: dict[str, dict[str, str]] = {}
    for key, requested in attributes.items():
        if requested in (None, '', 'n/a'):
            if checks is not None:
                checks.append({"attribute": key, "requested": requested, "rule": "ignored_placeholder"})
            continue
        actual = known.get(key.upper())
        # Missing metadata is unknown. matched_attributes can retain a valid RDF
        # value even when the scalar attributes projection shows another value.
        matched_value = matched.get(key.upper(), "")
        matched_used = False
        if actual is None:
            rule = "unknown_scalar_no_exclusion"
        elif _attribute_values_compatible(str(actual), str(requested)):
            rule = "scalar_normalized_slug_and_operator_overlap"
        elif key.upper() == "SECAO" and cable_section_matches(candidate, str(requested), str(actual)):
            rule = "catalogue_cable_nominal_section"
        else:
            matched_used = True
            if _attribute_values_compatible(str(matched_value), str(requested)):
                rule = "matched_rdf_label_normalized_slug_and_operator_overlap"
            else:
                rule = "attribute_conflict"
                conflicts[key] = {'requested': str(requested), 'candidate': str(actual)}
        if checks is not None:
            checks.append({
                "attribute": key, "requested": requested, "scalar_value": actual,
                "matched_label_considered": str(matched_value) if matched_used else None,
                "rule": rule, "excluded": rule == "attribute_conflict",
            })
    return conflicts


def _candidate_ordering(
    original: list[ServiceCandidate],
    deduplicated: list[ServiceCandidate],
    limited: list[ServiceCandidate],
    *,
    compatible: list[ServiceCandidate] | None = None,
) -> dict[str, Any]:
    """Record rank-changing retrieval checks by code and occurrence, without copying descriptions."""
    def describe(candidates: list[ServiceCandidate]) -> list[dict[str, Any]]:
        return [
            {"code": candidate.codigo_sinapi, "score": candidate.score, "caderno": candidate.caderno,
             "component": candidate.componente, "position": position}
            for position, candidate in enumerate(candidates)
        ]

    winners = {id(candidate) for candidate in deduplicated}
    duplicate_positions = []
    for position, candidate in enumerate(original):
        if id(candidate) not in winners:
            duplicate_positions.append(position)
        else:
            winners.remove(id(candidate))
    eligible = deduplicated if compatible is None else compatible
    limited_ids = {id(candidate) for candidate in limited}
    limited_out = [
        snapshot for candidate, snapshot in zip(eligible, describe(eligible))
        if id(candidate) not in limited_ids
    ]
    return {
        "rule": "_dedupe_service_candidates_and_candidate_limit",
        "retrieved": describe(original),
        "deduplicated_and_sorted": describe(deduplicated),
        "duplicates_removed_positions": duplicate_positions,
        "limited_out": limited_out,
        "accepted": describe(limited),
    }


def _emit_candidate_cut(
    audit: Any,
    original: list[ServiceCandidate],
    deduplicated: list[ServiceCandidate],
    compatible: list[ServiceCandidate],
    limited: list[ServiceCandidate],
    limit: int,
    **metadata: Any,
) -> None:
    winner = {item.codigo_sinapi: item for item in deduplicated}
    origins = {id(item) for item in deduplicated}
    removed_duplicates = []
    for position, item in enumerate(original):
        if id(item) in origins:
            origins.remove(id(item))
            continue
        retained = winner[item.codigo_sinapi]
        removed_duplicates.append({
            "occurrence": audit.occurrence(item), "retained_occurrence": audit.occurrence(retained),
            "original_position": position, "code": item.codigo_sinapi,
            "reason": "lower_score" if item.score < retained.score else "first_at_equal_score",
        })
    audit.emit(
        "candidate_cut",
        input_occurrences=[audit.occurrence(item) for item in original],
        deduplication=removed_duplicates,
        after_deduplication_and_sort=[audit.occurrence(item) for item in deduplicated],
        before_limit=[audit.occurrence(item) for item in compatible],
        limit=limit,
        retained=[audit.occurrence(item) for item in limited],
        discarded_by_limit=[audit.occurrence(item) for item in compatible[limit:]],
        sort=["score_desc", "matched_count_desc", "first_branch_order_asc", "codigo_sinapi_asc",
              "descricao_asc", "stable_input_order"],
        **metadata,
    )


@retrieval_stage("candidate_retrieval")
def _retrieve_class_component_branches(
    *,
    kg_store: KGStoreProtocol,
    retrieval_inputs: list[dict[str, Any]],
    limit_candidates: int,
    product_text: str = "",
    trace_recorder: LocalTraceRecorder | None = None,
) -> tuple[
    list[dict[str, Any]],
    list[ServiceCandidate],
    dict[str, dict[str, Any]],
]:
    component_branches: list[dict[str, Any]] = []
    global_candidates: list[ServiceCandidate] = []
    candidate_branch_by_code: dict[str, dict[str, Any]] = {}
    candidate_branch_score_by_code: dict[str, int] = {}
    candidate_branch_order_by_code: dict[str, int] = {}

    retrieval_checks = []
    audit = RETRIEVAL_AUDIT.get()
    occurrence_branches = {}
    trace_branches = {}
    target_inches = explicit_target_inches(product_text)
    for branch_order, item in enumerate(retrieval_inputs):
        component_item: ClassComponentResolutionCandidate = item["component_item"]
        attrs = item["attributes"]
        lineage = item.get("retrieval_identity", {})
        branch_id = lineage.get("branch_id") or (audit.identify() if audit is not None else None)
        def search(attributes: dict[str, Any]) -> list[ServiceCandidate]:
            has_constraints = any(value not in (None, '', 'n/a') for value in attributes.values())
            return [
                candidate
                for original_component in expanded_components
                for candidate in
                kg_store.search_services(
                    caderno=component_item.caderno,
                    componente=original_component,
                    attributes=attributes,
                    limit=None if has_constraints else limit_candidates,
                    functional_group_id=component_item.grupo_funcional_id,
                )
            ]

        with audit_scope(**(lineage | {"branch_id": branch_id})), _capture_retrieval_queries(kg_store) as sparql_queries:
            start = len(audit.queries) if audit is not None else 0
            expanded_components = kg_store.original_components_for_normalized(
                component_item.caderno,
                component_item.componente,
            )
            write_expansion_ids = audit.queries[start:] if audit is not None else []
            initial_start = len(audit.queries) if audit is not None else 0
            with audit_scope(search_pass="initial"):
                candidates = search(attrs)
            initial_candidates = candidates
            initial_ids = audit.queries[initial_start:] if audit is not None else []
            diameter = attrs.get("DIAMETRO")
            corrected_diameter = (
                catalogue_diameter(candidates, target_inches, diameter)
                if target_inches is not None and isinstance(diameter, str)
                else None
            )
            corrected_ids = []
            if corrected_diameter is not None:
                attrs = {**attrs, "DIAMETRO": corrected_diameter}
                corrected_start = len(audit.queries) if audit is not None else 0
                with audit_scope(search_pass="corrected"):
                    candidates = search(attrs)
                corrected_ids = audit.queries[corrected_start:] if audit is not None else []
            if audit is not None:
                audit.emit(
                    "branch_retrieval", branch_id=branch_id, branch_order=branch_order,
                    attribute_call_id=item.get("attribute_audit", {}).get("call_id"),
                    normalized_component=component_item.componente, original_components_used=expanded_components,
                    caderno=component_item.caderno, group_id=component_item.grupo_funcional_id,
                    expansion_queries=write_expansion_ids, initial_queries=initial_ids,
                    corrected_queries=corrected_ids,
                    initial_occurrences=[audit.occurrence(candidate) for candidate in initial_candidates],
                    used_occurrences=[audit.occurrence(candidate) for candidate in candidates],
                    used_search_pass="corrected" if corrected_diameter is not None else "initial",
                    requested_before=item["attributes"], requested_after=attrs,
                    initial_diameter=diameter, target_inches=str(target_inches) if target_inches is not None else None,
                    corrected_diameter=corrected_diameter, correction_rule="catalogue_diameter",
                    correction_status=("applied" if corrected_diameter is not None else
                                       "no_explicit_target_inches" if target_inches is None else
                                       "no_extracted_diameter" if not isinstance(diameter, str) else "not_applied"),
                )
        retrieved = candidates
        deduplicated = _dedupe_service_candidates(retrieved)
        candidates = deduplicated
        excluded = []
        compatible = []
        attribute_checks = []
        for candidate in candidates:
            checks = [] if audit is not None else None
            conflicts = _candidate_attribute_conflicts(candidate, attrs, checks)
            if audit is not None:
                attribute_checks.append({"occurrence": audit.occurrence(candidate), "comparisons": checks,
                                         "conflicts": conflicts, "retained": not bool(conflicts)})
            if conflicts:
                excluded.append({'code': candidate.codigo_sinapi, 'conflicts': conflicts})
            else:
                compatible.append(candidate)
        candidates = compatible[:limit_candidates]
        used_functional_group_filter = bool(component_item.grupo_funcional_id)
        sparql_query = (
            sparql_queries[-1]
            if sparql_queries else getattr(kg_store, "last_sparql_query", None)
        )
        branch = {
            "caderno": component_item.caderno,
            "componente": component_item.componente,
            "normalized_component": component_item.componente,
            "expanded_components": expanded_components,
            "grupo_funcional_id": component_item.grupo_funcional_id,
            "grupo_funcional_label": component_item.grupo_funcional_label,
            "used_functional_group_filter": used_functional_group_filter,
            "attributes": attrs,
            "extracted_attributes": item["attributes"],
            "rationale": component_item.rationale,
            "attribute_rationale": item.get("attribute_rationale"),
            "attribute_audit": {
                **item.get("attribute_audit", {}),
                "retrieval_attributes_before": item["attributes"],
                "retrieval_attributes_after": attrs,
            },
            "excluded_attribute_conflicts": excluded,
            "sparql_query": sparql_query,
            "sparql_queries": sparql_queries,
            "candidates": [candidate.model_dump() for candidate in candidates],
        }
        if trace_recorder is not None:
            retrieval_checks.append({
                "branch": [component_item.caderno, component_item.componente, component_item.grupo_funcional_id],
                "attribute_call_id": branch["attribute_audit"].get("call_id"),
                "attribute_audit": branch["attribute_audit"],
                "ordering": _candidate_ordering(retrieved, deduplicated, candidates, compatible=compatible),
                "conflicts": excluded,
            })
        if corrected_diameter is not None:
            branch["catalogue_diameter_correction"] = {
                "extracted": diameter,
                "used": corrected_diameter,
                "target_inches": str(target_inches),
            }
            branch["attribute_audit"]["retrieval_correction"] = {
                "rule": "catalogue_diameter", "name": "DIAMETRO",
                "original": diameter, "result": corrected_diameter,
                "reason": "equivalencia_dimensional_com_evidencia_no_servico_alvo",
            }
        component_branches.append(branch)
        if audit is not None:
            trace_branches[id(branch)] = branch_id
            _emit_candidate_cut(audit, retrieved, deduplicated, compatible, candidates, limit_candidates,
                                level="branch", branch_id=branch_id, attribute_checks=attribute_checks)
        for candidate in candidates:
            if audit is not None:
                occurrence_branches[audit.occurrence(candidate)] = branch_id
            global_candidates.append(candidate)
            previous_score = candidate_branch_score_by_code.get(
                candidate.codigo_sinapi,
                -1,
            )
            previous_order = candidate_branch_order_by_code.get(
                candidate.codigo_sinapi,
            )
            if candidate.score > previous_score or (
                candidate.score == previous_score
                and (previous_order is None or branch_order < previous_order)
            ):
                candidate_branch_score_by_code[candidate.codigo_sinapi] = candidate.score
                candidate_branch_by_code[candidate.codigo_sinapi] = branch
            if previous_order is None or branch_order < previous_order:
                candidate_branch_order_by_code[candidate.codigo_sinapi] = branch_order

    merged = _dedupe_service_candidates(
        global_candidates,
        branch_order_by_code=candidate_branch_order_by_code,
    )
    limited = merged[:limit_candidates]
    if audit is not None:
        _emit_candidate_cut(audit, global_candidates, merged, merged, limited, limit_candidates,
                            level="consolidation", input_branches=occurrence_branches,
                            sort_branch_order_by_code=candidate_branch_order_by_code,
                            metadata_branch_by_code={code: trace_branches[id(branch)]
                                                     for code, branch in candidate_branch_by_code.items()})
    if trace_recorder is not None:
        trace_recorder.record_step(
            step="candidate_retrieval_checks", prompt="", metadata={"limit_candidates": limit_candidates},
            elapsed_seconds=0, output={
                "branches": retrieval_checks,
                "consolidation": _candidate_ordering(global_candidates, merged, limited),
            },
        )
    return component_branches, limited, candidate_branch_by_code


def _disambiguate_class_component_candidates(
    *,
    product: TextualProduct,
    text: str,
    component_branches: list[dict[str, Any]],
    global_candidates: list[ServiceCandidate],
    model_key: str,
    temperature: float,
    reasoning_effort: str | None,
    langfuse_enabled: bool,
    disambiguation_mode: str,
    disambiguation_top_k: int,
    token_usage_collector: TokenUsageCollector | None,
    trace_recorder: LocalTraceRecorder | None,
) -> DisambiguationResult | None:
    if not global_candidates:
        if trace_recorder is not None:
            trace_recorder.not_executed("global_disambiguation", "sem_candidatos")
        return None
    disambiguation_top_k = max(1, int(disambiguation_top_k))
    if disambiguation_mode == "rank":
        if trace_recorder is not None:
            trace_recorder.not_executed("global_disambiguation", "selecao_por_posicao")
        return disambiguate_by_candidate_rank(
            global_candidates,
            limit=disambiguation_top_k,
        )
    return disambiguate_global_kg(
        product=product,
        caderno_branches=[
            {
                "caderno": "component_resolution_by_caderno",
                "component_branches": component_branches,
            }
        ],
        candidates=global_candidates,
        model_key=model_key,
        chunk_text=text,
        temperature=temperature,
        reasoning_effort=reasoning_effort,
        langfuse_enabled=langfuse_enabled,
        disambiguation_top_k=disambiguation_top_k,
        token_usage_collector=token_usage_collector,
        trace_recorder=trace_recorder,
    )


def _filter_component_result(
    component_result: ClassComponentResolutionResult,
    all_component_entries: list[dict[str, Any]],
    component_top_k: int | None,
) -> list[ClassComponentResolutionCandidate]:
    valid_pairs = {
        (
            entry["caderno"],
            entry["componente"],
            entry.get("grupo_funcional_id") or "",
        )
        for entry in all_component_entries
    }
    group_by_triple: dict[tuple[str, str, str], dict[str, str]] = {}
    group_ids_by_pair: dict[tuple[str, str], set[str]] = {}
    for entry in all_component_entries:
        group_id = entry.get("grupo_funcional_id") or ""
        if not group_id:
            continue
        group_by_triple[
            (entry["caderno"], entry["componente"], group_id)
        ] = {
            "grupo_funcional_id": group_id,
            "grupo_funcional_label": entry.get("grupo_funcional_label") or "",
        }
        group_ids_by_pair.setdefault(
            (entry["caderno"], entry["componente"]),
            set(),
        ).add(group_id)
    selected_component_items: list[ClassComponentResolutionCandidate] = []
    seen_pairs: set[tuple[str, str, str]] = set()
    audit = ValidationAudit("_filter_component_result", component_result)
    raw = component_result.component_candidates
    for position, item in enumerate(raw):
        original = item
        group_id = (item.grupo_funcional_id or "").strip()
        if not group_id:
            possible_group_ids = group_ids_by_pair.get((item.caderno, item.componente), set())
            if len(possible_group_ids) == 1:
                group_id = next(iter(possible_group_ids))
        pair = (item.caderno, item.componente, group_id)
        if pair not in valid_pairs:
            audit.item(original, position, "rejected", "par_caderno_componente_sem_associacao_admissivel")
            continue
        if pair in seen_pairs:
            audit.item(original, position, "deduplicated", "par_caderno_componente_ja_aceito")
            continue
        seen_pairs.add(pair)
        group_label = (item.grupo_funcional_label or "").strip()
        if not group_label:
            group_label = group_by_triple.get(pair, {}).get("grupo_funcional_label", "")
        item = ClassComponentResolutionCandidate(
            caderno=item.caderno,
            componente=item.componente,
            grupo_funcional_id=group_id or None,
            grupo_funcional_label=group_label or None,
            rationale=item.rationale,
        )
        selected_component_items.append(item)
        audit.accept(original, position, item, len(selected_component_items) - 1)
        if component_top_k is not None and len(selected_component_items) >= component_top_k:
            audit.limit(raw, position)
            break
    audit.finish(
        [item.model_dump() for item in selected_component_items],
        offered=all_component_entries, indicated=raw, accepted=selected_component_items,
        fields=("caderno", "componente", "grupo_funcional_id"),
    )
    return selected_component_items


def _build_class_component_result_item(
    *,
    product: TextualProduct,
    product_counter: int,
    sinapi_class_result: SinapiClassClassificationResult,
    functional_group_result: FunctionalGroupClassificationResult,
    caderno_result: CadernoClassificationResult,
    component_resolution: dict[str, Any],
    component_branches: list[dict[str, Any]],
    global_candidates: list[ServiceCandidate],
    candidate_branch_by_code: dict[str, dict[str, Any]],
    disambiguation_result: DisambiguationResult | None,
) -> dict[str, Any]:
    by_code = {candidate.codigo_sinapi: candidate for candidate in global_candidates}
    accepted, rejected = {}, []
    audit = ValidationAudit("conferencia_final_costlink", disambiguation_result)
    choices = disambiguation_result.candidates if disambiguation_result else []
    for position, choice in enumerate(choices):
        code = choice.code.strip()
        candidate = by_code.get(code)
        if candidate is None:
            rejected.append(code)
            audit.item(choice, position, "rejected", "codigo_nao_oferecido")
        elif code not in accepted:
            accepted[code] = DisambiguationCandidate(
                code=code, description=candidate.descricao, justification=choice.justification
            )
            audit.accept(choice, position, accepted[code], len(accepted) - 1)
        else:
            audit.item(choice, position, "deduplicated", "codigo_ja_aceito")
    final_result = (
        DisambiguationResult(candidates=list(accepted.values()))
        if disambiguation_result is not None else None
    )
    if final_result is not None and audit.record.get("call_id"):
        audit.finish(final_result, offered=[{"code": code} for code in by_code],
                     indicated=(audit.record.get("structured_response") or {}).get("candidates", choices),
                     accepted=final_result.candidates, fields=("code",))
    final_audit = (
        result_audit(final_result) if final_result is not None and audit.record.get("call_id")
        else skipped("selecao_por_posicao" if global_candidates else "sem_candidatos")
    )
    selected_candidates = [by_code[code] for code in accepted]
    if not selected_candidates and global_candidates:
        selected_candidates = [global_candidates[0]]

    selected_component_branches: list[dict[str, Any]] = []
    for candidate in selected_candidates:
        branch = candidate_branch_by_code.get(candidate.codigo_sinapi)
        if branch and branch not in selected_component_branches:
            selected_component_branches.append(branch)

    if not selected_component_branches and component_branches:
        selected_component_branches = [component_branches[0]]

    selected_candidate = selected_candidates[0] if selected_candidates else None
    selected_branch = selected_component_branches[0] if selected_component_branches else {}
    classification = Classification(
        caderno=(
            selected_candidate.caderno
            if selected_candidate is not None
            else str(selected_branch.get("caderno") or "")
        ),
        componente=(
            selected_candidate.componente
            if selected_candidate is not None
            else str(selected_branch.get("componente") or "")
        ),
        trecho=product.product_text,
        rationale=product.rationale,
    )

    return {
        "product_id": f"p{product_counter}",
        "product_text": product.product_text,
        "source_excerpt": product.source_excerpt,
        "sinapi_classification": sinapi_class_result.model_dump(),
        "functional_group_classification": functional_group_result.model_dump(),
        "caderno_classification": caderno_result.model_dump(),
        "component_resolution": component_resolution,
        "classification": classification.model_dump(),
        "extracted_attributes": selected_branch.get("attributes") or {},
        "component_branches": component_branches,
        "selected_component_branches": selected_component_branches,
        "caderno_branches": [],
        "candidates": [candidate.model_dump() for candidate in global_candidates],
        "disambiguation": final_result.model_dump() if final_result is not None else None,
        "decision_audit": {
            KG_STAGES[0]: result_audit(sinapi_class_result),
            KG_STAGES[1]: result_audit(functional_group_result),
            KG_STAGES[2]: result_audit(caderno_result),
            KG_STAGES[3]: component_resolution.get("decision_audit", {}),
            KG_STAGES[4]: [branch.get("attribute_audit", {}) for branch in component_branches],
            KG_STAGES[5]: final_audit,
        },
        **({"invalid_disambiguation_codes": rejected} if rejected else {}),
        "correction": {
            "enabled": False,
            "max_retries": 0,
            "attempts": [],
        },
    }


def _build_partial_class_component_result_item(
    *,
    product: TextualProduct,
    product_counter: int,
    sinapi_class_result: SinapiClassClassificationResult,
    functional_group_result: FunctionalGroupClassificationResult | None = None,
    caderno_result: CadernoClassificationResult | None = None,
    component_resolution: dict[str, Any] | None = None,
    failure_stage: str,
    trace_recorder: LocalTraceRecorder | None = None,
) -> dict[str, Any]:
    stage_results = {
        KG_STAGES[0]: result_audit(sinapi_class_result),
        KG_STAGES[1]: result_audit(functional_group_result),
        KG_STAGES[2]: result_audit(caderno_result),
        KG_STAGES[3]: (component_resolution or {}).get("decision_audit", {}),
    }
    reason = f"fluxo_interrompido_em_{failure_stage}"
    if trace_recorder is not None:
        trace_recorder.mark_remaining(KG_STAGES, reason)
    classification = {
        "caderno": None,
        "componente": None,
        "trecho": product.product_text,
        "rationale": product.rationale,
    }
    return {
        "product_id": f"p{product_counter}",
        "product_text": product.product_text,
        "source_excerpt": product.source_excerpt,
        "sinapi_classification": sinapi_class_result.model_dump(),
        "functional_group_classification": (
            functional_group_result.model_dump()
            if functional_group_result is not None
            else FunctionalGroupClassificationResult().model_dump()
        ),
        "caderno_classification": (
            caderno_result.model_dump()
            if caderno_result is not None
            else CadernoClassificationResult(items=[]).model_dump()
        ),
        "component_resolution": component_resolution or {"input_count": 0, "selected": []},
        "classification": classification,
        "extracted_attributes": {},
        "component_branches": [],
        "selected_component_branches": [],
        "caderno_branches": [],
        "candidates": [],
        "disambiguation": None,
        "partial": True,
        "failure_stage": failure_stage,
        "decision_audit": {stage: stage_results.get(stage) or skipped(reason) for stage in KG_STAGES},
        "correction": {
            "enabled": False,
            "max_retries": 0,
            "attempts": [],
        },
    }


def _run_pipeline_class_component(
    *,
    text: str,
    products: list[TextualProduct],
    kg_store: KGStoreProtocol,
    available_class_codes: set[str],
    allowed_sinapi_classes: list[str] | None,
    model_key: str,
    limit_candidates: int,
    functional_group_top_k: int | None,
    caderno_top_k: int | None,
    component_top_k: int | None,
    temperature: float,
    reasoning_effort: str | None,
    langfuse_enabled: bool,
    disambiguation_mode: str,
    disambiguation_top_k: int,
    token_usage_collector: TokenUsageCollector | None,
    trace_recorder: LocalTraceRecorder | None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    product_counter = 0

    for product in products:
        product_classification_text = product.product_text
        sinapi_class_result = classify_sinapi_classes(
            product_classification_text,
            model_key=model_key,
            kg_store=kg_store,
            allowed_sinapi_classes=allowed_sinapi_classes,
            chunk_text=text,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            token_usage_collector=token_usage_collector,
            trace_recorder=trace_recorder,
        )
        sinapi_class_codes: list[str] = []
        for candidate in sinapi_class_result.classes:
            code = candidate.codigo.strip().upper()
            if code and code in available_class_codes and code not in sinapi_class_codes:
                sinapi_class_codes.append(code)
        if not sinapi_class_codes:
            results.append(
                _build_partial_class_component_result_item(
                    product=product,
                    product_counter=product_counter,
                    sinapi_class_result=sinapi_class_result,
                    failure_stage="sinapi_class",
                    trace_recorder=trace_recorder,
                )
            )
            product_counter += 1
            continue

        functional_group_result = classify_functional_groups(
            product,
            sinapi_class_codes=sinapi_class_codes,
            model_key=model_key,
            kg_store=kg_store,
            chunk_text=text,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            token_usage_collector=token_usage_collector,
            trace_recorder=trace_recorder,
            functional_group_top_k=functional_group_top_k,
        )
        functional_groups = _functional_group_result_as_list(functional_group_result)
        caderno_entries = _caderno_entries_for_functional_groups(
            kg_store,
            functional_groups,
        )
        if not caderno_entries:
            results.append(
                _build_partial_class_component_result_item(
                    product=product,
                    product_counter=product_counter,
                    sinapi_class_result=sinapi_class_result,
                    functional_group_result=functional_group_result,
                    failure_stage="functional_group",
                    trace_recorder=trace_recorder,
                )
            )
            product_counter += 1
            continue
        caderno_result = classify_cadernos_by_functional_group(
            product,
            caderno_entries=caderno_entries,
            model_key=model_key,
            kg_store=kg_store,
            chunk_text=text,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            token_usage_collector=token_usage_collector,
            trace_recorder=trace_recorder,
            caderno_top_k=caderno_top_k,
        )
        selected_caderno_signatures = {
            (item.caderno, item.grupo_funcional_id or "")
            for item in caderno_result.items
        }
        if not selected_caderno_signatures:
            results.append(
                _build_partial_class_component_result_item(
                    product=product,
                    product_counter=product_counter,
                    sinapi_class_result=sinapi_class_result,
                    functional_group_result=functional_group_result,
                    caderno_result=caderno_result,
                    failure_stage="caderno",
                    trace_recorder=trace_recorder,
                )
            )
            product_counter += 1
            continue

        all_component_entries = _component_entries_for_functional_groups(
            kg_store,
            functional_groups,
        )
        all_component_entries = [
            entry
            for entry in all_component_entries
            if (
                entry["caderno"],
                entry.get("grupo_funcional_id") or "",
            )
            in selected_caderno_signatures
        ]
        if not all_component_entries:
            results.append(
                _build_partial_class_component_result_item(
                    product=product,
                    product_counter=product_counter,
                    sinapi_class_result=sinapi_class_result,
                    functional_group_result=functional_group_result,
                    caderno_result=caderno_result,
                    failure_stage="component_entries",
                    trace_recorder=trace_recorder,
                )
            )
            product_counter += 1
            continue
        component_resolution: dict[str, Any] = {
            "input_count": len(all_component_entries),
            "selected": [],
        }

        classe_label = ",".join(sinapi_class_codes)
        component_result = resolve_product_components_by_caderno(
            product,
            classe_codigo=classe_label,
            component_entries=all_component_entries,
            model_key=model_key,
            chunk_text=text,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            token_usage_collector=token_usage_collector,
            trace_recorder=trace_recorder,
        )
        selected_component_items = _filter_component_result(
            component_result, all_component_entries, component_top_k
        )
        component_resolution["selected"] = [item.model_dump() for item in selected_component_items]
        component_resolution["decision_audit"] = result_audit(component_result)


        if not selected_component_items:
            results.append(
                _build_partial_class_component_result_item(
                    product=product,
                    product_counter=product_counter,
                    sinapi_class_result=sinapi_class_result,
                    functional_group_result=functional_group_result,
                    caderno_result=caderno_result,
                    component_resolution=component_resolution,
                    failure_stage="component_resolution",
                    trace_recorder=trace_recorder,
                )
            )
            product_counter += 1
            continue

        retrieval_inputs: list[dict[str, Any]] = []

        for component_item in selected_component_items:
            retrieval = RETRIEVAL_AUDIT.get()
            branch_identity = {}
            if retrieval is not None:
                signature = (component_item.caderno, component_item.componente, component_item.grupo_funcional_id or "")
                related_classes = list(dict.fromkeys(entry["classe"] for entry in all_component_entries if
                    entry.get("classe") and (
                        entry["caderno"], entry["componente"], entry.get("grupo_funcional_id") or ""
                    ) == signature))
                branch_identity = {
                    "branch_id": retrieval.identify(),
                    "classes": related_classes,
                    "group_id": component_item.grupo_funcional_id,
                    "caderno": component_item.caderno,
                    "normalized_component": component_item.componente,
                }
                retrieval.emit("branch_formed", **branch_identity)
            with audit_scope(**branch_identity):
                attribute_result = resolve_product_attributes(
                    product,
                    component_item.caderno,
                    component_item.componente,
                    product.source_excerpt,
                    functional_group_id=component_item.grupo_funcional_id,
                    model_key=model_key,
                    kg_store=kg_store,
                    chunk_text=text,
                    temperature=temperature,
                    reasoning_effort=reasoning_effort,
                    langfuse_enabled=langfuse_enabled,
                    token_usage_collector=token_usage_collector,
                    validate_catalog=True,
                    trace_recorder=trace_recorder,
                )
            attrs = {
                attr.name: attr.value
                for attr in attribute_result.attributes
                if attr.value not in (None, "", "n/a")
            }
            retrieval_inputs.append(
                {
                    "component_item": component_item,
                    "attributes": attrs,
                    "attribute_rationale": attribute_result.rationale,
                    "attribute_audit": result_audit(attribute_result),
                    "retrieval_identity": branch_identity,
                }
            )

        with audit_scope(k=limit_candidates):
            component_branches, global_candidates, candidate_branch_by_code = (
                _retrieve_class_component_branches(
                    kg_store=kg_store,
                    retrieval_inputs=retrieval_inputs,
                    limit_candidates=limit_candidates,
                    product_text=product.product_text,
                    trace_recorder=trace_recorder,
                )
            )
            disambiguation_result = _disambiguate_class_component_candidates(
                product=product,
                text=text,
                component_branches=component_branches,
                global_candidates=global_candidates,
                model_key=model_key,
                temperature=temperature,
                reasoning_effort=reasoning_effort,
                langfuse_enabled=langfuse_enabled,
                disambiguation_mode=disambiguation_mode,
                disambiguation_top_k=disambiguation_top_k,
                token_usage_collector=token_usage_collector,
                trace_recorder=trace_recorder,
            )

        results.append(
            _build_class_component_result_item(
                product=product,
                product_counter=product_counter,
                sinapi_class_result=sinapi_class_result,
                functional_group_result=functional_group_result,
                caderno_result=caderno_result,
                component_resolution=component_resolution,
                component_branches=component_branches,
                global_candidates=global_candidates,
                candidate_branch_by_code=candidate_branch_by_code,
                disambiguation_result=disambiguation_result,
            )
        )
        product_counter += 1

    return results


def _run_pipeline_class_component_variants(
    *,
    text: str,
    products: list[TextualProduct],
    kg_store: KGStoreProtocol,
    available_class_codes: set[str],
    allowed_sinapi_classes: list[str] | None,
    model_key: str,
    limit_candidates_values: list[int],
    functional_group_top_k: int | None,
    caderno_top_k: int | None,
    component_top_k: int | None,
    temperature: float,
    reasoning_effort: str | None,
    langfuse_enabled: bool,
    disambiguation_mode: str,
    disambiguation_top_k: int,
    trace_recorders_by_limit: dict[int, LocalTraceRecorder] | None,
) -> dict[int, dict[str, Any]]:
    prefix_token_usage_collector = TokenUsageCollector()
    prefix_trace_recorder = (
        next(iter(trace_recorders_by_limit.values()))
        if trace_recorders_by_limit
        else None
    )
    results_by_limit: dict[int, list[dict[str, Any]]] = {
        limit: []
        for limit in limit_candidates_values
    }
    collectors_by_limit: dict[int, TokenUsageCollector] = {}
    product_counter = 0

    for product in products:
        product_classification_text = product.product_text
        sinapi_class_result = classify_sinapi_classes(
            product_classification_text,
            model_key=model_key,
            kg_store=kg_store,
            allowed_sinapi_classes=allowed_sinapi_classes,
            chunk_text=text,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            token_usage_collector=prefix_token_usage_collector,
            trace_recorder=prefix_trace_recorder,
        )
        sinapi_class_codes: list[str] = []
        for candidate in sinapi_class_result.classes:
            code = candidate.codigo.strip().upper()
            if code and code in available_class_codes and code not in sinapi_class_codes:
                sinapi_class_codes.append(code)
        if not sinapi_class_codes:
            partial_item = _build_partial_class_component_result_item(
                product=product,
                product_counter=product_counter,
                sinapi_class_result=sinapi_class_result,
                failure_stage="sinapi_class",
                trace_recorder=prefix_trace_recorder,
            )
            for limit_candidates in limit_candidates_values:
                results_by_limit[limit_candidates].append(copy.deepcopy(partial_item))
            product_counter += 1
            continue

        functional_group_result = classify_functional_groups(
            product,
            sinapi_class_codes=sinapi_class_codes,
            model_key=model_key,
            kg_store=kg_store,
            chunk_text=text,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            token_usage_collector=prefix_token_usage_collector,
            trace_recorder=prefix_trace_recorder,
            functional_group_top_k=functional_group_top_k,
        )
        functional_groups = _functional_group_result_as_list(functional_group_result)
        caderno_entries = _caderno_entries_for_functional_groups(
            kg_store,
            functional_groups,
        )
        if not caderno_entries:
            partial_item = _build_partial_class_component_result_item(
                product=product,
                product_counter=product_counter,
                sinapi_class_result=sinapi_class_result,
                functional_group_result=functional_group_result,
                failure_stage="functional_group",
                trace_recorder=prefix_trace_recorder,
            )
            for limit_candidates in limit_candidates_values:
                results_by_limit[limit_candidates].append(copy.deepcopy(partial_item))
            product_counter += 1
            continue
        caderno_result = classify_cadernos_by_functional_group(
            product,
            caderno_entries=caderno_entries,
            model_key=model_key,
            kg_store=kg_store,
            chunk_text=text,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            token_usage_collector=prefix_token_usage_collector,
            trace_recorder=prefix_trace_recorder,
            caderno_top_k=caderno_top_k,
        )
        selected_caderno_signatures = {
            (item.caderno, item.grupo_funcional_id or "")
            for item in caderno_result.items
        }
        if not selected_caderno_signatures:
            partial_item = _build_partial_class_component_result_item(
                product=product,
                product_counter=product_counter,
                sinapi_class_result=sinapi_class_result,
                functional_group_result=functional_group_result,
                caderno_result=caderno_result,
                failure_stage="caderno",
                trace_recorder=prefix_trace_recorder,
            )
            for limit_candidates in limit_candidates_values:
                results_by_limit[limit_candidates].append(copy.deepcopy(partial_item))
            product_counter += 1
            continue

        all_component_entries = _component_entries_for_functional_groups(
            kg_store,
            functional_groups,
        )
        all_component_entries = [
            entry
            for entry in all_component_entries
            if (
                entry["caderno"],
                entry.get("grupo_funcional_id") or "",
            )
            in selected_caderno_signatures
        ]
        if not all_component_entries:
            partial_item = _build_partial_class_component_result_item(
                product=product,
                product_counter=product_counter,
                sinapi_class_result=sinapi_class_result,
                functional_group_result=functional_group_result,
                caderno_result=caderno_result,
                failure_stage="component_entries",
                trace_recorder=prefix_trace_recorder,
            )
            for limit_candidates in limit_candidates_values:
                results_by_limit[limit_candidates].append(copy.deepcopy(partial_item))
            product_counter += 1
            continue
        component_resolution: dict[str, Any] = {
            "input_count": len(all_component_entries),
            "selected": [],
        }

        classe_label = ",".join(sinapi_class_codes)
        component_result = resolve_product_components_by_caderno(
            product,
            classe_codigo=classe_label,
            component_entries=all_component_entries,
            model_key=model_key,
            chunk_text=text,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            token_usage_collector=prefix_token_usage_collector,
            trace_recorder=prefix_trace_recorder,
        )
        selected_component_items = _filter_component_result(
            component_result, all_component_entries, component_top_k
        )
        component_resolution["selected"] = [item.model_dump() for item in selected_component_items]
        component_resolution["decision_audit"] = result_audit(component_result)


        if not selected_component_items:
            partial_item = _build_partial_class_component_result_item(
                product=product,
                product_counter=product_counter,
                sinapi_class_result=sinapi_class_result,
                functional_group_result=functional_group_result,
                caderno_result=caderno_result,
                component_resolution=component_resolution,
                failure_stage="component_resolution",
                trace_recorder=prefix_trace_recorder,
            )
            for limit_candidates in limit_candidates_values:
                results_by_limit[limit_candidates].append(copy.deepcopy(partial_item))
            product_counter += 1
            continue

        retrieval_inputs: list[dict[str, Any]] = []
        for component_item in selected_component_items:
            retrieval = RETRIEVAL_AUDIT.get()
            branch_identity = {}
            if retrieval is not None:
                signature = (component_item.caderno, component_item.componente, component_item.grupo_funcional_id or "")
                related_classes = list(dict.fromkeys(entry["classe"] for entry in all_component_entries if
                    entry.get("classe") and (
                        entry["caderno"], entry["componente"], entry.get("grupo_funcional_id") or ""
                    ) == signature))
                branch_identity = {
                    "branch_id": retrieval.identify(),
                    "classes": related_classes,
                    "group_id": component_item.grupo_funcional_id,
                    "caderno": component_item.caderno,
                    "normalized_component": component_item.componente,
                }
                retrieval.emit("branch_formed", **branch_identity)
            with audit_scope(**branch_identity):
                attribute_result = resolve_product_attributes(
                    product,
                    component_item.caderno,
                    component_item.componente,
                    product.source_excerpt,
                    functional_group_id=component_item.grupo_funcional_id,
                    model_key=model_key,
                    kg_store=kg_store,
                    chunk_text=text,
                    temperature=temperature,
                    reasoning_effort=reasoning_effort,
                    langfuse_enabled=langfuse_enabled,
                    token_usage_collector=prefix_token_usage_collector,
                    validate_catalog=True,
                    trace_recorder=prefix_trace_recorder,
                )
            attrs = {
                attr.name: attr.value
                for attr in attribute_result.attributes
                if attr.value not in (None, "", "n/a")
            }
            retrieval_inputs.append(
                {
                    "component_item": component_item,
                    "attributes": attrs,
                    "attribute_rationale": attribute_result.rationale,
                    "attribute_audit": result_audit(attribute_result),
                    "retrieval_identity": branch_identity,
                }
            )

        prefix_steps = (
            copy.deepcopy(prefix_trace_recorder.steps)
            if prefix_trace_recorder is not None
            else None
        )
        for limit_candidates in limit_candidates_values:
            variant_token_usage_collector = _clone_token_usage_collector(
                prefix_token_usage_collector
            )
            variant_trace_recorder = (
                trace_recorders_by_limit.get(limit_candidates)
                if trace_recorders_by_limit
                else None
            )
            if variant_trace_recorder is not None and prefix_steps is not None:
                variant_trace_recorder.steps = copy.deepcopy(prefix_steps)

            with audit_scope(k=limit_candidates):
                component_branches, global_candidates, candidate_branch_by_code = (
                    _retrieve_class_component_branches(
                        kg_store=kg_store,
                        retrieval_inputs=retrieval_inputs,
                        limit_candidates=limit_candidates,
                        product_text=product.product_text,
                        trace_recorder=variant_trace_recorder,
                    )
                )
                disambiguation_result = _disambiguate_class_component_candidates(
                    product=product,
                    text=text,
                    component_branches=component_branches,
                    global_candidates=global_candidates,
                    model_key=model_key,
                    temperature=temperature,
                    reasoning_effort=reasoning_effort,
                    langfuse_enabled=langfuse_enabled,
                    disambiguation_mode=disambiguation_mode,
                    disambiguation_top_k=disambiguation_top_k,
                    token_usage_collector=variant_token_usage_collector,
                    trace_recorder=variant_trace_recorder,
                )
                collectors_by_limit[limit_candidates] = variant_token_usage_collector
            results_by_limit[limit_candidates].append(
                _build_class_component_result_item(
                    product=product,
                    product_counter=product_counter,
                    sinapi_class_result=sinapi_class_result,
                    functional_group_result=functional_group_result,
                    caderno_result=caderno_result,
                    component_resolution=component_resolution,
                    component_branches=component_branches,
                    global_candidates=global_candidates,
                    candidate_branch_by_code=candidate_branch_by_code,
                    disambiguation_result=disambiguation_result,
                )
            )

        product_counter += 1

    output_by_limit: dict[int, dict[str, Any]] = {}
    for limit_candidates in limit_candidates_values:
        recorder = (
            trace_recorders_by_limit.get(limit_candidates)
            if trace_recorders_by_limit
            else None
        )
        collector = collectors_by_limit.get(limit_candidates)
        if collector is None:
            if recorder is not prefix_trace_recorder:
                _copy_trace_steps(prefix_trace_recorder, recorder)
            collector = _clone_token_usage_collector(prefix_token_usage_collector)
        output_by_limit[limit_candidates] = {
            "pipeline_result": results_by_limit[limit_candidates],
            "token_usage": collector.to_dict(),
                "pipeline_metadata": {
                    "disambiguation_mode": disambiguation_mode,
                    "disambiguation_top_k": disambiguation_top_k,
                    "limit_candidates": limit_candidates,
                    "functional_group_top_k": functional_group_top_k,
                "caderno_top_k": caderno_top_k,
                "component_top_k": component_top_k,
                "component_resolution": "normalized",
                "candidate_limit_mode": "global",
                "allowed_sinapi_classes": allowed_sinapi_classes,
            },
        }
    return output_by_limit


@retrieval_run
def run_pipeline(
    text: str,
    *,
    model_key: str = "gpt-5-mini",
    graphdb_endpoint: str = DEFAULT_CHAIN_KG_QUERY_ENDPOINT,
    limit_candidates: int = 20,
    functional_group_top_k: int | None = DEFAULT_FUNCTIONAL_GROUP_TOP_K,
    caderno_top_k: int | None = DEFAULT_CADERNO_TOP_K,
    component_top_k: int | None = DEFAULT_COMPONENT_TOP_K,
    allowed_sinapi_classes: list[str] | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    disambiguation_mode: str = "llm",
    disambiguation_top_k: int = 1,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
    pipeline_metadata: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if functional_group_top_k is not None and functional_group_top_k < 1:
        raise ValueError("functional_group_top_k must be >= 1")
    if caderno_top_k is not None and caderno_top_k < 1:
        raise ValueError("caderno_top_k must be >= 1")
    if component_top_k is not None and component_top_k < 1:
        raise ValueError("component_top_k must be >= 1")
    if disambiguation_top_k < 1:
        raise ValueError("disambiguation_top_k must be >= 1")
    kg_store = GraphDBKGStore(graphdb_endpoint)
    with audit_scope(stage="load_catalogue_classes"):
        available_classes = kg_store.require_sinapi_classes()
    class_context = _normalize_allowed_sinapi_classes(
        allowed_sinapi_classes,
        available_classes,
    )
    available_class_codes = set(class_context)
    source_text = text.strip()
    if pipeline_metadata is not None:
        pipeline_metadata.update(
            {
                "disambiguation_mode": disambiguation_mode,
                "disambiguation_top_k": disambiguation_top_k,
                "limit_candidates": limit_candidates,
                "functional_group_top_k": functional_group_top_k,
                "caderno_top_k": caderno_top_k,
                "component_top_k": component_top_k,
                "component_resolution": "normalized",
                "candidate_limit_mode": "global",
                "allowed_sinapi_classes": allowed_sinapi_classes,
            }
        )
    products = [
        TextualProduct(
            product_text=source_text,
            source_excerpt=source_text,
            rationale=None,
        )
    ]
    with service_input_context(text):
        return _run_pipeline_class_component(
            text=text,
            products=products,
            kg_store=kg_store,
            available_class_codes=available_class_codes,
            allowed_sinapi_classes=allowed_sinapi_classes,
            model_key=model_key,
            limit_candidates=limit_candidates,
            functional_group_top_k=functional_group_top_k,
            caderno_top_k=caderno_top_k,
            component_top_k=component_top_k,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            disambiguation_mode=disambiguation_mode,
            disambiguation_top_k=disambiguation_top_k,
            token_usage_collector=token_usage_collector,
            trace_recorder=trace_recorder,
        )


@retrieval_run
def run_pipeline_variants_with_usage(
    text: str,
    *,
    model_key: str = "gpt-5-mini",
    graphdb_endpoint: str = DEFAULT_CHAIN_KG_QUERY_ENDPOINT,
    limit_candidates_values: list[int],
    functional_group_top_k: int | None = DEFAULT_FUNCTIONAL_GROUP_TOP_K,
    caderno_top_k: int | None = DEFAULT_CADERNO_TOP_K,
    component_top_k: int | None = DEFAULT_COMPONENT_TOP_K,
    allowed_sinapi_classes: list[str] | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    disambiguation_mode: str = "llm",
    disambiguation_top_k: int = 1,
    trace_recorders_by_limit: dict[int, LocalTraceRecorder] | None = None,
) -> dict[int, dict[str, Any]]:
    if functional_group_top_k is not None and functional_group_top_k < 1:
        raise ValueError("functional_group_top_k must be >= 1")
    if caderno_top_k is not None and caderno_top_k < 1:
        raise ValueError("caderno_top_k must be >= 1")
    if component_top_k is not None and component_top_k < 1:
        raise ValueError("component_top_k must be >= 1")
    if disambiguation_top_k < 1:
        raise ValueError("disambiguation_top_k must be >= 1")
    kg_store = GraphDBKGStore(graphdb_endpoint)
    with audit_scope(stage="load_catalogue_classes"):
        available_classes = kg_store.require_sinapi_classes()
    class_context = _normalize_allowed_sinapi_classes(
        allowed_sinapi_classes,
        available_classes,
    )
    available_class_codes = set(class_context)
    source_text = text.strip()
    products = [
        TextualProduct(
            product_text=source_text,
            source_excerpt=source_text,
            rationale=None,
        )
    ]
    with service_input_context(text):
        return _run_pipeline_class_component_variants(
            text=source_text,
            products=products,
            kg_store=kg_store,
            available_class_codes=available_class_codes,
            allowed_sinapi_classes=allowed_sinapi_classes,
            model_key=model_key,
            limit_candidates_values=limit_candidates_values,
            functional_group_top_k=functional_group_top_k,
            caderno_top_k=caderno_top_k,
            component_top_k=component_top_k,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            disambiguation_mode=disambiguation_mode,
            disambiguation_top_k=disambiguation_top_k,
            trace_recorders_by_limit=trace_recorders_by_limit,
        )


def run_pipeline_with_usage(
    text: str,
    *,
    model_key: str = "gpt-5-mini",
    graphdb_endpoint: str = DEFAULT_CHAIN_KG_QUERY_ENDPOINT,
    limit_candidates: int = 20,
    functional_group_top_k: int | None = DEFAULT_FUNCTIONAL_GROUP_TOP_K,
    caderno_top_k: int | None = DEFAULT_CADERNO_TOP_K,
    component_top_k: int | None = DEFAULT_COMPONENT_TOP_K,
    allowed_sinapi_classes: list[str] | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    disambiguation_mode: str = "llm",
    disambiguation_top_k: int = 1,
    trace_recorder: LocalTraceRecorder | None = None,
) -> dict[str, Any]:
    token_usage_collector = TokenUsageCollector()
    pipeline_metadata: dict[str, Any] = {}
    try:
        pipeline_result = run_pipeline(
            text,
            model_key=model_key,
            graphdb_endpoint=graphdb_endpoint,
            limit_candidates=limit_candidates,
            functional_group_top_k=functional_group_top_k,
            caderno_top_k=caderno_top_k,
            component_top_k=component_top_k,
            allowed_sinapi_classes=allowed_sinapi_classes,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            disambiguation_mode=disambiguation_mode,
            disambiguation_top_k=disambiguation_top_k,
            token_usage_collector=token_usage_collector,
            trace_recorder=trace_recorder,
            pipeline_metadata=pipeline_metadata,
        )
    except Exception as exc:
        setattr(exc, "token_usage", token_usage_collector.to_dict())
        raise
    return {
        "pipeline_result": pipeline_result,
        "token_usage": token_usage_collector.to_dict(),
        "pipeline_metadata": pipeline_metadata,
    }


def main() -> None:
    available = ", ".join(list_models())
    parser = argparse.ArgumentParser(
        description=(
            "Chain KG: Produto textual → Classe SINAPI → Caderno → Componente → Atributos "
            "→ Busca RDF → Desambiguação"
        )
    )
    parser.add_argument("text", type=str)
    parser.add_argument("--model", type=str, default="gpt-5-mini", help=f"Modelo: {available}")
    parser.add_argument("--graphdb-endpoint", type=str, default=DEFAULT_CHAIN_KG_QUERY_ENDPOINT)
    parser.add_argument("--limit-candidates", type=int, default=20)
    parser.add_argument(
        "--functional-group-top-k",
        type=int,
        default=DEFAULT_FUNCTIONAL_GROUP_TOP_K,
        help="Limite opcional de grupos funcionais; omitido mantém todos os válidos selecionados.",
    )
    parser.add_argument(
        "--caderno-top-k",
        type=int,
        default=DEFAULT_CADERNO_TOP_K,
        help="Limite opcional de caminhos de caderno; omitido mantém todos os válidos selecionados.",
    )
    parser.add_argument(
        "--component-top-k",
        type=int,
        default=DEFAULT_COMPONENT_TOP_K,
        help="Limite opcional de caminhos de componente; omitido mantém todos os válidos selecionados. O limite de candidatos continua global.",
    )
    parser.add_argument(
        "--sinapi-classes",
        nargs="+",
        default=None,
        help="Restringe a classificação às classes SINAPI informadas, ex.: INEL INHI PINT.",
    )
    parser.add_argument("--temperature", type=float, default=0)
    parser.add_argument(
        "--reasoning-effort",
        choices=["none", "off", "false", "on", "true", "minimal", "low", "medium", "high"],
        default=None,
    )
    parser.add_argument("--disambiguation-mode", choices=["llm", "rank"], default="llm")
    parser.add_argument(
        "--disambiguation-top-k",
        type=int,
        default=1,
        help="Número máximo de serviços SINAPI retornados pela desambiguação final.",
    )
    parser.add_argument("--langfuse", action="store_true", help="Habilita tracing Langfuse")
    args = parser.parse_args()

    try:
        results = run_pipeline(
            args.text,
            model_key=args.model,
            graphdb_endpoint=args.graphdb_endpoint,
            limit_candidates=args.limit_candidates,
            functional_group_top_k=args.functional_group_top_k,
            caderno_top_k=args.caderno_top_k,
            component_top_k=args.component_top_k,
            allowed_sinapi_classes=args.sinapi_classes,
            temperature=args.temperature,
            reasoning_effort=args.reasoning_effort,
            langfuse_enabled=args.langfuse,
            disambiguation_mode=args.disambiguation_mode,
            disambiguation_top_k=args.disambiguation_top_k,
        )
    except GraphDBPreflightError as exc:
        parser.exit(2, f"{exc}\n")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
