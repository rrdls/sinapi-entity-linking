"""Semantic baseline: chunk text -> Qdrant retrieval -> LLM reranking."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from chain_kg.pipeline import (  # noqa: E402
    LocalTraceRecorder,
    TokenUsageCollector,
    _invoke_structured,
)
from config.models import get_llm, list_models  # noqa: E402
from decision_audit import (  # noqa: E402
    AuditableResult,
    ValidationAudit,
    result_audit,
    skipped,
    structured_with_diagnostics,
)
from time import perf_counter
from src.retrieval_audit import ACTIVE as RETRIEVAL_AUDIT, audit_scope, retrieval_run, json_bytes  # noqa: E402
from selection_schema import closed_selection_schema  # noqa: E402
from disambiguation_prompt_common import (  # noqa: E402
    format_disambiguation_candidates,
    service_input_context,
)
from semantic_baseline.prompts import format_rerank_prompt  # noqa: E402
from sinapi.qdrant_simple import QdrantSinapi  # noqa: E402
from sinapi.catalog_revision import (  # noqa: E402
    DEFAULT_CATALOG_COLLECTION,
    DEFAULT_CATALOG_DENSE_MODEL,
    DEFAULT_CATALOG_DENSE_VECTOR_SIZE,
)


DEFAULT_COLLECTION = DEFAULT_CATALOG_COLLECTION
DEFAULT_QDRANT_URL = "http://localhost:6333"
DEFAULT_DENSE_PROVIDER = "ollama"
DEFAULT_DENSE_MODEL = DEFAULT_CATALOG_DENSE_MODEL
DEFAULT_DENSE_VECTOR_SIZE = DEFAULT_CATALOG_DENSE_VECTOR_SIZE


class BaselineCandidateChoice(BaseModel):
    code: str = Field(description="Código SINAPI do candidato escolhido")
    description: str = Field(description="Descrição completa do candidato escolhido")
    justification: str = Field(description="Justificativa técnica curta")


class BaselineRerankResult(AuditableResult):
    candidates: list[BaselineCandidateChoice] = Field(
        description="Serviços SINAPI escolhidos entre os candidatos recuperados",
    )


def _baseline_rerank_result_model(disambiguation_top_k: int) -> type[BaseModel]:
    top_k = max(1, int(disambiguation_top_k))

    class DynamicBaselineRerankResult(AuditableResult):
        candidates: list[BaselineCandidateChoice] = Field(
            max_length=top_k,
            description=f"Até {top_k} serviço(s) SINAPI escolhido(s) entre os candidatos recuperados",
        )

    DynamicBaselineRerankResult.__name__ = f"BaselineRerankResultTop{top_k}"
    return DynamicBaselineRerankResult


def _coerce_rerank_result(
    result: BaseModel,
    *,
    disambiguation_top_k: int,
) -> BaselineRerankResult:
    top_k = max(1, int(disambiguation_top_k))
    raw = list(getattr(result, "candidates", []) or [])
    audit = ValidationAudit("_coerce_rerank_result", result)
    audit.limit(raw, top_k - 1)
    return audit.finish(BaselineRerankResult(candidates=raw[:top_k]))


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _metadata_value(metadata: dict[str, Any], key: str) -> Any:
    value = metadata.get(key)
    if value is not None:
        return value
    nested = metadata.get("metadata")
    if isinstance(nested, dict):
        return nested.get(key)
    return None


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _candidate_from_document(document: Any, rank: int) -> dict[str, Any]:
    metadata = dict(document.metadata or {})
    code = str(_metadata_value(metadata, "codigo_sinapi") or _metadata_value(metadata, "codigo") or "").strip()
    description = str(_metadata_value(metadata, "descricao") or document.page_content or "").strip()
    return {
        "rank": rank,
        "code": code,
        "description": description,
        "caderno": _metadata_value(metadata, "caderno"),
        "componente": _metadata_value(metadata, "componente"),
        "normalized_component": _metadata_value(metadata, "normalized_component"),
        "classe_sinapi": _as_list(_metadata_value(metadata, "classe_sinapi")),
        "classe_sinapi_primary": _metadata_value(metadata, "classe_sinapi_primary")
        or (_as_list(_metadata_value(metadata, "classe_sinapi"))[0] if _as_list(_metadata_value(metadata, "classe_sinapi")) else None),
        "grupo_funcional_id": _metadata_value(metadata, "grupo_funcional_id"),
        "grupo_funcional_label": _metadata_value(metadata, "grupo_funcional_label"),
        "grupo_sinapi": _metadata_value(metadata, "grupo_sinapi"),
        "attributes": _metadata_value(metadata, "attributes") or {},
        "attribute_pairs": _as_list(_metadata_value(metadata, "attribute_pairs")),
        "composition_items": _as_list(_metadata_value(metadata, "composition_items")),
        "composition_items_count": _metadata_value(metadata, "composition_items_count"),
        "kg_uri": _metadata_value(metadata, "kg_uri"),
    }


def _format_candidates_for_prompt(candidates: list[dict[str, Any]]) -> str:
    return format_disambiguation_candidates(candidates)


def _class_filter_options(sinapi_classes: list[str] | None) -> list[dict[str, str]] | None:
    if not sinapi_classes:
        return None
    return [
        {"key": "classe_sinapi", "value": str(code).strip().upper()}
        for code in sinapi_classes
        if str(code).strip()
    ]


def retrieve_candidates(
    text: str,
    *,
    collection_name: str = DEFAULT_COLLECTION,
    qdrant_url: str = DEFAULT_QDRANT_URL,
    dense_provider: str = DEFAULT_DENSE_PROVIDER,
    dense_model: str = DEFAULT_DENSE_MODEL,
    dense_vector_size: int = DEFAULT_DENSE_VECTOR_SIZE,
    dense_base_url: str | None = None,
    dense_api_key: str | None = None,
    retrieval_mode: str = "hybrid",
    top_k: int = 20,
    sinapi_classes: list[str] | None = None,
) -> list[dict[str, Any]]:
    qdrant = QdrantSinapi(
        collection_name=collection_name,
        qdrant_url=qdrant_url,
        dense_provider=dense_provider,
        dense_model=dense_model,
        dense_size=dense_vector_size,
        dense_base_url=dense_base_url,
        dense_api_key=dense_api_key,
    )
    documents = qdrant.similarity_search(
        text,
        k=top_k,
        mode=retrieval_mode,
        metadata_any_filters=_class_filter_options(sinapi_classes),
        deduplicate=True,
    )
    return [
        _candidate_from_document(document, rank=idx + 1)
        for idx, document in enumerate(documents)
    ]


def _candidate_index(candidates: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        str(candidate.get("code") or "").strip(): candidate
        for candidate in candidates
        if str(candidate.get("code") or "").strip()
    }


def _selected_candidates(
    rerank_result: BaselineRerankResult,
    retrieved_candidates: list[dict[str, Any]],
    *,
    disambiguation_top_k: int = 1,
) -> list[dict[str, Any]]:
    by_code = _candidate_index(retrieved_candidates)
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    audit = ValidationAudit("_selected_candidates", rerank_result)
    for position, choice in enumerate(rerank_result.candidates):
        code = str(choice.code).strip()
        if not code or code in seen or code not in by_code:
            audit.item(choice, position, "deduplicated" if code in seen else "rejected",
                       "codigo_ja_aceito" if code in seen else "codigo_nao_oferecido")
            continue
        item = dict(by_code[code])
        item["justification"] = choice.justification
        item["llm_description"] = choice.description
        selected.append(item)
        seen.add(code)
        returned = _disambiguation_payload([item])["candidates"]
        if returned:
            changed = choice.model_dump() != returned[0]
            audit.item(choice, position, "corrected" if changed else "accepted",
                       "dados_do_candidato_recuperado" if changed else "admitido",
                       result=returned[0], result_position=len(selected) - 1)
        else:
            audit.item(choice, position, "rejected_in_serialization", "candidato_sem_descricao_ou_codigo")
        if len(selected) >= max(1, int(disambiguation_top_k)):
            audit.limit(rerank_result.candidates, position)
            break
    payload = _disambiguation_payload(selected)
    audit.finish(payload, offered=[{"code": code} for code in by_code],
                 indicated=(audit.record.get("structured_response") or {}).get("candidates", rerank_result.candidates),
                 accepted=payload["candidates"], fields=("code",))
    return selected


def _disambiguation_payload(selected_candidates: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "candidates": [
            {
                "code": candidate.get("code"),
                "description": candidate.get("description"),
                "justification": candidate.get("justification") or "",
            }
            for candidate in selected_candidates
            if candidate.get("code") and candidate.get("description")
        ]
    }


def _build_result_item(
    *,
    text: str,
    retrieved_candidates: list[dict[str, Any]],
    selected_candidates: list[dict[str, Any]],
    rerank_result: BaselineRerankResult | None,
) -> dict[str, Any]:
    top = selected_candidates[0] if selected_candidates else {}
    class_codes = []
    for candidate in selected_candidates:
        for code in candidate.get("classe_sinapi") or []:
            code_text = str(code).strip()
            if code_text and code_text not in class_codes:
                class_codes.append(code_text)

    group = None
    for candidate in selected_candidates:
        group_id = candidate.get("grupo_funcional_id")
        class_code = (candidate.get("classe_sinapi") or [candidate.get("classe_sinapi_primary") or ""])[0]
        if not group_id:
            continue
        group = {
            "classe": class_code,
            "grupo_funcional_id": group_id,
            "grupo_funcional_label": candidate.get("grupo_funcional_label"),
            "trecho": text,
            "rationale": "Derivado dos metadados do candidato recuperado.",
        }
        break

    component_branches = []
    seen_components: set[tuple[str | None, str | None, str | None]] = set()
    for candidate in selected_candidates:
        component = candidate.get("componente")
        normalized_component = candidate.get("normalized_component")
        if not normalized_component:
            continue
        key = (
            str(candidate.get("caderno")) if candidate.get("caderno") else None,
            str(normalized_component),
            str(candidate.get("grupo_funcional_id")) if candidate.get("grupo_funcional_id") else None,
        )
        if key in seen_components:
            continue
        component_branches.append(
            {
                "caderno": candidate.get("caderno"),
                "componente": component,
                "normalized_component": normalized_component,
                "grupo_funcional_id": candidate.get("grupo_funcional_id"),
                "grupo_funcional_label": candidate.get("grupo_funcional_label"),
                "rationale": candidate.get("justification"),
            }
        )
        seen_components.add(key)

    pool = _candidate_index(retrieved_candidates)
    rejected = [choice.code.strip() for choice in rerank_result.candidates
                if choice.code.strip() not in pool] if rerank_result else []

    return {
        "product_id": "p1",
        "product_text": text,
        "source_excerpt": text,
        "sinapi_classification": {
            "classes": [
                {
                    "codigo": code,
                    "descricao": None,
                    "trecho": text,
                    "rationale": "Derivado dos metadados dos candidatos selecionados.",
                }
                for code in class_codes
            ]
        },
        "functional_group_classification": {"group": group},
        "caderno_classification": {
            "items": [
                {
                    "caderno": top.get("caderno"),
                    "classe": top.get("classe_sinapi_primary"),
                    "grupo_funcional_id": top.get("grupo_funcional_id"),
                    "grupo_funcional_label": top.get("grupo_funcional_label"),
                    "trecho": text,
                    "rationale": top.get("justification"),
                }
            ]
            if top.get("caderno")
            else []
        },
        "component_resolution": {
            "component_candidates": component_branches
        },
        "classification": {
            "caderno": top.get("caderno"),
            "componente": top.get("componente"),
            "trecho": text,
            "rationale": top.get("justification"),
        },
        "extracted_attributes": {},
        "component_branches": component_branches,
        "caderno_branches": [],
        "candidates": retrieved_candidates,
        "disambiguation": _disambiguation_payload(selected_candidates)
        if rerank_result is not None
        else None,
        "decision_audit": {"llm_rerank": result_audit(rerank_result)},
        **({"invalid_disambiguation_codes": rejected} if rejected else {}),
        "correction": {
            "enabled": False,
            "max_retries": 0,
            "attempts": [],
        },
    }


@retrieval_run
def run_pipeline(
    text: str,
    *,
    model_key: str = "gpt-5-mini",
    collection_name: str = DEFAULT_COLLECTION,
    qdrant_url: str = DEFAULT_QDRANT_URL,
    dense_provider: str = DEFAULT_DENSE_PROVIDER,
    dense_model: str = DEFAULT_DENSE_MODEL,
    dense_vector_size: int = DEFAULT_DENSE_VECTOR_SIZE,
    dense_base_url: str | None = None,
    dense_api_key: str | None = None,
    retrieval_mode: str = "hybrid",
    top_k: int = 20,
    sinapi_classes: list[str] | None = None,
    disambiguation_mode: str = "llm",
    disambiguation_top_k: int = 1,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    token_usage_collector: TokenUsageCollector | None = None,
    trace_recorder: LocalTraceRecorder | None = None,
    pipeline_metadata: dict[str, Any] | None = None,
    precomputed_candidates: list[dict[str, Any]] | None = None,
    precomputed_retrieval: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    source_text = text.strip()
    if not source_text:
        if trace_recorder is not None:
            trace_recorder.not_executed("retrieval_qdrant", "entrada_vazia")
            trace_recorder.not_executed("llm_rerank", "entrada_vazia")
        return []
    if disambiguation_top_k < 1:
        raise ValueError("disambiguation_top_k must be >= 1")

    start_retrieval = perf_counter()
    if precomputed_candidates is None:
        candidates = retrieve_candidates(
            source_text,
            collection_name=collection_name,
            qdrant_url=qdrant_url,
            dense_provider=dense_provider,
            dense_model=dense_model,
            dense_vector_size=dense_vector_size,
            dense_base_url=dense_base_url,
            dense_api_key=dense_api_key,
            retrieval_mode=retrieval_mode,
            top_k=top_k,
            sinapi_classes=sinapi_classes,
        )
    else:
        candidates = [dict(candidate) for candidate in precomputed_candidates[:top_k]]
    retrieval_duration = (
        precomputed_retrieval["duration_seconds"] if precomputed_retrieval is not None
        else perf_counter() - start_retrieval
    )
    retrieval = RETRIEVAL_AUDIT.get()
    if retrieval is not None:
        retrieval.emit(
            "baseline_candidate_conversion", input_is_precomputed=precomputed_candidates is not None,
            precomputed_retrieval=precomputed_retrieval,
            candidates=retrieval.content(json_bytes(candidates), "baseline-candidates"),
            duration_seconds=retrieval_duration,
        )
    if pipeline_metadata is not None:
        pipeline_metadata.update(
            {
                "baseline": "semantic_qdrant_llm",
                "collection_name": collection_name,
                "qdrant_url": qdrant_url,
                "dense_provider": dense_provider,
                "dense_model": dense_model,
                "dense_vector_size": dense_vector_size,
                "retrieval_mode": retrieval_mode,
                "top_k": top_k,
                "sinapi_classes": sinapi_classes,
                "disambiguation_mode": disambiguation_mode,
                "disambiguation_top_k": disambiguation_top_k,
                "retrieved_count": len(candidates),
            }
        )

    if trace_recorder is not None:
        trace_recorder.record_step(
            step="retrieval_qdrant",
            prompt=source_text,
            metadata={
                "collection_name": collection_name,
                "qdrant_url": qdrant_url,
                "retrieval_mode": retrieval_mode,
                "top_k": top_k,
                "sinapi_classes": sinapi_classes,
                "disambiguation_mode": disambiguation_mode,
                "disambiguation_top_k": disambiguation_top_k,
            },
            output={"candidates": candidates, "precomputed_retrieval": precomputed_retrieval},
            elapsed_seconds=retrieval_duration,
            token_usage_calls=[],
        )

    if not candidates:
        if trace_recorder is not None:
            trace_recorder.not_executed("llm_rerank", "sem_candidatos")
        rerank_result = BaselineRerankResult(candidates=[])
        rerank_result._decision_audit = skipped("sem_candidatos")
        return [
            _build_result_item(
                text=source_text,
                retrieved_candidates=[],
                selected_candidates=[],
                rerank_result=rerank_result,
            )
        ]

    if disambiguation_mode == "rank":
        if trace_recorder is not None:
            trace_recorder.not_executed("llm_rerank", "selecao_por_posicao")
        rerank_result = BaselineRerankResult(candidates=[])
        rerank_result._decision_audit = skipped("selecao_por_posicao")
        selected = candidates[:disambiguation_top_k]
        for candidate in selected:
            candidate["justification"] = (
                "Selected by candidate ranking without LLM disambiguation."
            )
        return [
            _build_result_item(
                text=source_text,
                retrieved_candidates=candidates,
                selected_candidates=selected,
                rerank_result=rerank_result,
            )
        ]

    with service_input_context(source_text):
        llm = get_llm(
            model_key,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
        )
        structured_llm = structured_with_diagnostics(llm, closed_selection_schema(
            _baseline_rerank_result_model(disambiguation_top_k), BaselineCandidateChoice,
            code=_candidate_index(candidates),
        ))
        rendered_candidates = _format_candidates_for_prompt(candidates)
        prompt = format_rerank_prompt(
            chunk_text=source_text,
            candidates=rendered_candidates,
            disambiguation_top_k=disambiguation_top_k,
        )
        with audit_scope(stage="llm_rerank", k=top_k, method=retrieval_mode):
            if retrieval is not None:
                retrieval.emit("final_baseline_candidates", rendered_candidates=rendered_candidates)
            raw_rerank_result = _invoke_structured(
                structured_llm,
                prompt,
                config={
                    "callbacks": [
                        token_usage_collector.callback_for_step(
                            step="llm_rerank",
                            model_key=model_key,
                            metadata={
                                "retrieval_mode": retrieval_mode,
                                "top_k": top_k,
                                "retrieved_count": len(candidates),
                                "disambiguation_top_k": disambiguation_top_k,
                            },
                        )
                    ]
                }
                if token_usage_collector is not None
                else None,
                step="llm_rerank",
                metadata={
                    "retrieval_mode": retrieval_mode,
                    "top_k": top_k,
                    "retrieved_count": len(candidates),
                    "disambiguation_top_k": disambiguation_top_k,
                },
                token_usage_collector=token_usage_collector,
                trace_recorder=trace_recorder,
            )
    rerank_result = _coerce_rerank_result(
        raw_rerank_result,
        disambiguation_top_k=disambiguation_top_k,
    )
    selected = _selected_candidates(
        rerank_result,
        candidates,
        disambiguation_top_k=disambiguation_top_k,
    )
    return [
        _build_result_item(
            text=source_text,
            retrieved_candidates=candidates,
            selected_candidates=selected,
            rerank_result=rerank_result,
        )
    ]


def run_pipeline_with_usage(
    text: str,
    *,
    model_key: str = "gpt-5-mini",
    collection_name: str = DEFAULT_COLLECTION,
    qdrant_url: str = DEFAULT_QDRANT_URL,
    dense_provider: str = DEFAULT_DENSE_PROVIDER,
    dense_model: str = DEFAULT_DENSE_MODEL,
    dense_vector_size: int = DEFAULT_DENSE_VECTOR_SIZE,
    dense_base_url: str | None = None,
    dense_api_key: str | None = None,
    retrieval_mode: str = "hybrid",
    top_k: int = 20,
    sinapi_classes: list[str] | None = None,
    disambiguation_mode: str = "llm",
    disambiguation_top_k: int = 1,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    trace_recorder: LocalTraceRecorder | None = None,
    precomputed_candidates: list[dict[str, Any]] | None = None,
    precomputed_retrieval: dict[str, Any] | None = None,
) -> dict[str, Any]:
    token_usage_collector = TokenUsageCollector()
    pipeline_metadata: dict[str, Any] = {}
    try:
        pipeline_result = run_pipeline(
            text,
            model_key=model_key,
            collection_name=collection_name,
            qdrant_url=qdrant_url,
            dense_provider=dense_provider,
            dense_model=dense_model,
            dense_vector_size=dense_vector_size,
            dense_base_url=dense_base_url,
            dense_api_key=dense_api_key,
            retrieval_mode=retrieval_mode,
            top_k=top_k,
            sinapi_classes=sinapi_classes,
            disambiguation_mode=disambiguation_mode,
            disambiguation_top_k=disambiguation_top_k,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            langfuse_enabled=langfuse_enabled,
            token_usage_collector=token_usage_collector,
            trace_recorder=trace_recorder,
            pipeline_metadata=pipeline_metadata,
            precomputed_candidates=precomputed_candidates,
            precomputed_retrieval=precomputed_retrieval,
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
    parser = argparse.ArgumentParser(
        description="Semantic baseline: chunk text -> Qdrant retrieval -> LLM reranking"
    )
    parser.add_argument("text", type=str)
    parser.add_argument("--model", type=str, default="gpt-5-mini", help=f"Modelo: {', '.join(list_models())}")
    parser.add_argument("--collection", default=DEFAULT_COLLECTION)
    parser.add_argument("--qdrant-url", default=DEFAULT_QDRANT_URL)
    parser.add_argument("--dense-provider", default=DEFAULT_DENSE_PROVIDER)
    parser.add_argument("--dense-model", default=DEFAULT_DENSE_MODEL)
    parser.add_argument("--dense-vector-size", type=int, default=DEFAULT_DENSE_VECTOR_SIZE)
    parser.add_argument("--dense-base-url", default=None)
    parser.add_argument("--dense-api-key", default=None)
    parser.add_argument("--retrieval-mode", choices=["dense", "sparse", "hybrid"], default="hybrid")
    parser.add_argument("--top-k", type=int, default=20)
    parser.add_argument("--sinapi-classes", nargs="+", default=None)
    parser.add_argument("--disambiguation-mode", choices=["llm", "rank"], default="llm")
    parser.add_argument(
        "--disambiguation-top-k",
        type=int,
        default=1,
        help="Número máximo de serviços SINAPI retornados pela desambiguação final.",
    )
    parser.add_argument("--temperature", type=float, default=0)
    parser.add_argument(
        "--reasoning-effort",
        choices=["none", "off", "false", "on", "true", "minimal", "low", "medium", "high"],
        default=None,
    )
    parser.add_argument("--langfuse", action="store_true")
    args = parser.parse_args()

    output = run_pipeline_with_usage(
        args.text,
        model_key=args.model,
        collection_name=args.collection,
        qdrant_url=args.qdrant_url,
        dense_provider=args.dense_provider,
        dense_model=args.dense_model,
        dense_vector_size=args.dense_vector_size,
        dense_base_url=args.dense_base_url,
        dense_api_key=args.dense_api_key,
        retrieval_mode=args.retrieval_mode,
        top_k=args.top_k,
        sinapi_classes=args.sinapi_classes,
        disambiguation_mode=args.disambiguation_mode,
        disambiguation_top_k=args.disambiguation_top_k,
        temperature=args.temperature,
        reasoning_effort=args.reasoning_effort,
        langfuse_enabled=args.langfuse,
    )
    print(json.dumps(_jsonable(output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
