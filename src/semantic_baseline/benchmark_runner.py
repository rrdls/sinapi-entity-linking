#!/usr/bin/env python3
"""Benchmark runner for the semantic Qdrant + LLM baseline."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from uuid import uuid4

import httpx
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from chain_kg.pipeline import LocalTraceRecorder  # noqa: E402
from config.models import list_models, resolve_llm_config  # noqa: E402
from disambiguation_prompt_common import service_input_context  # noqa: E402
from evidence_persistence import persistence_failed
from evaluation_kg.benchmark_artifacts import (  # noqa: E402
    atomic_json, code_fingerprint, current_result,
    read_result, save_plan,
)
from dataset.chunk_loader import has_coded_gold, load_chunks, load_gold_standards  # noqa: E402
from evaluation_kg.evaluator import evaluate_experiment, evaluate_single, print_report  # noqa: E402
from semantic_baseline.pipeline import (  # noqa: E402
    DEFAULT_COLLECTION,
    DEFAULT_DENSE_MODEL,
    DEFAULT_DENSE_PROVIDER,
    DEFAULT_DENSE_VECTOR_SIZE,
    DEFAULT_QDRANT_URL,
    run_pipeline_with_usage,
)


BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"
TRACES_DIR = BASE_DIR / "traces"
RETRIEVAL_AUDIT_DIR: Path | None = None


def _slugify_folder_part(value: str | None) -> str | None:
    if not value:
        return None
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip()).strip("-")
    return slug.lower() or None


def infer_project_name(chunks_path: str | Path) -> str | None:
    path = Path(chunks_path)
    if path.parent.name == "chunks" and path.parent.parent.name:
        return _slugify_folder_part(path.parent.parent.name)
    stem = path.stem
    if stem.endswith("-all"):
        stem = stem[:-4]
    return _slugify_folder_part(stem)


def get_experiment_folder(
    model_key: str,
    experiment_id: str | None = None,
    project_name: str | None = None,
) -> str:
    base = f"{model_key}-{experiment_id}" if experiment_id else model_key
    project_slug = _slugify_folder_part(project_name)
    return f"{project_slug}-{base}" if project_slug else base


def with_k_suffix(experiment_id: str | None, k_value: int) -> str:
    base = experiment_id or "semantic-baseline"
    suffix = f"k{k_value}"
    return base if base.endswith(f"-{suffix}") else f"{base}-{suffix}"


def with_reasoning_suffix(experiment_id: str | None, reasoning_effort: str | None) -> str | None:
    if not reasoning_effort:
        return experiment_id
    base = experiment_id or "semantic-baseline"
    suffix = f"reasoning-{_slugify_folder_part(reasoning_effort)}"
    return base if base.endswith(f"-{suffix}") else f"{base}-{suffix}"


def normalize_k_values(primary_k: int, values: list[int] | None) -> list[int]:
    raw_values = values if values else [primary_k]
    normalized = sorted({int(value) for value in raw_values if int(value) > 0})
    if not normalized:
        raise ValueError("At least one positive top-k value is required")
    return normalized


def get_result_path(
    model_key: str,
    query_id: str,
    experiment_id: str | None = None,
    project_name: str | None = None,
) -> Path:
    output_dir = RESULTS_DIR / get_experiment_folder(model_key, experiment_id, project_name)
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir / f"{query_id}.json"


def get_trace_path(
    model_key: str,
    query_id: str,
    experiment_id: str | None = None,
    project_name: str | None = None,
) -> Path:
    output_dir = TRACES_DIR / get_experiment_folder(model_key, experiment_id, project_name)
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir / f"{query_id}.json"


def is_completed(
    model_key: str,
    query_id: str,
    experiment_id: str | None = None,
    project_name: str | None = None,
    *,
    planned_input: dict | None = None,
) -> bool:
    path = get_result_path(model_key, query_id, experiment_id, project_name)
    row = current_result(path, query_id, planned_input) if planned_input else read_result(path)
    return bool(row and row.get("status") == "success" and row.get("chunk_id") == query_id)


def save_result(
    model_key: str,
    query_id: str,
    result: dict[str, Any],
    experiment_id: str | None = None,
    project_name: str | None = None,
) -> None:
    path = get_result_path(model_key, query_id, experiment_id, project_name)
    atomic_json(path, result)
    print(f"  Saved: {path}")


def save_report(
    model_key: str,
    experiment_id: str | None = None,
    project_name: str | None = None,
    *,
    print_summary: bool = False,
) -> None:
    folder = get_experiment_folder(model_key, experiment_id, project_name)
    results_path = RESULTS_DIR / folder
    report = evaluate_experiment(results_path, semantic_baseline=True)
    if print_summary:
        print_report(report)
    report_path = results_path / "report.json"
    atomic_json(report_path, report)
    print(f"Report saved to: {report_path}")


def run_benchmark_chunk_item(
    chunk: dict[str, Any],
    gold: dict[str, Any] | None,
    *,
    model_key: str,
    experiment_id: str | None,
    project_name: str | None,
    collection_name: str,
    qdrant_url: str,
    dense_provider: str,
    dense_model: str,
    dense_vector_size: int,
    dense_base_url: str | None,
    dense_api_key: str | None,
    retrieval_mode: str,
    top_k: int,
    sinapi_classes: list[str] | None,
    disambiguation_mode: str,
    disambiguation_top_k: int,
    temperature: float,
    reasoning_effort: str | None,
    langfuse_enabled: bool,
    local_trace_enabled: bool,
    precomputed_candidates: list[dict[str, Any]] | None = None,
    precomputed_retrieval: dict[str, Any] | None = None,
) -> dict[str, Any]:
    chunk_id = chunk["chunk_id"]
    chunk_text = chunk["text"]
    llm_config = resolve_llm_config(model_key, reasoning_effort)
    print(f"  Processing chunk: {chunk_id}")

    start_time = time.time()
    token_usage = {"totals": None, "calls": [], "call_count": 0, "calls_with_usage": 0}
    trace_recorder = None
    if local_trace_enabled:
        trace_path = get_trace_path(model_key, chunk_id, experiment_id, project_name)
        trace_recorder = LocalTraceRecorder(
            trace_id=f"{get_experiment_folder(model_key, experiment_id, project_name)}:{chunk_id}",
            trace_path=trace_path,
            retrieval_root=RETRIEVAL_AUDIT_DIR or TRACES_DIR.parent / "retrieval-audit",
            metadata={
                "chunk_id": chunk_id,
                "project_name": project_name,
                "model_key": model_key,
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
                "temperature": temperature,
                "reasoning_effort": reasoning_effort,
                "llm_config": llm_config,
            },
        )

    try:
        with service_input_context(chunk_text):
            pipeline_output = run_pipeline_with_usage(
                chunk_text,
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
                trace_recorder=trace_recorder,
                precomputed_candidates=precomputed_candidates,
                precomputed_retrieval=precomputed_retrieval,
            )
        pipeline_result = pipeline_output["pipeline_result"]
        token_usage = pipeline_output["token_usage"]
        pipeline_metadata = pipeline_output.get("pipeline_metadata") or {}
        status = "success"
        error = None
    except Exception as exc:
        pipeline_result = []
        pipeline_metadata = {}
        token_usage = getattr(exc, "token_usage", token_usage)
        status = "error"
        error = str(exc)
        if trace_recorder is not None:
            trace_recorder.mark_remaining(("retrieval_qdrant", "llm_rerank"), "interrupcao_do_processamento")
        print(f"  ERROR: {error}")

    elapsed = time.time() - start_time
    trace = {"enabled": False}
    if trace_recorder is not None:
        try:
            trace_recorder.write(status=status, error=error)
            trace = trace_recorder.result_ref()
        except Exception as trace_exc:
            persistence_failed()
            trace = {
                "enabled": True,
                "trace_id": trace_recorder.trace_id,
                "path": str(trace_recorder.trace_path),
                "write_error": str(trace_exc),
            }

    gold_items = gold.get("gold_items") if gold else None
    has_gold = bool(gold_items)
    has_extraction = bool(pipeline_result)
    return {
        "chunk_id": chunk_id,
        "page": chunk.get("page"),
        "source_name": chunk.get("source_name"),
        "source_type": chunk.get("source_type"),
        "project_name": project_name,
        "dedup_key": chunk.get("dedup_key"),
        "project_sources": chunk.get("project_sources"),
        "model_key": model_key,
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
        "temperature": temperature,
        "reasoning_effort": reasoning_effort,
        "llm_config": llm_config,
        "langfuse_enabled": langfuse_enabled,
        "local_trace_enabled": local_trace_enabled,
        "trace": trace,
        "status": status,
        "error": error,
        "has_gold": has_gold,
        "has_extraction": has_extraction,
        "gold_items": gold_items,
        "pipeline_result": pipeline_result,
        "pipeline_metadata": pipeline_metadata,
        "token_usage": token_usage,
        "elapsed_seconds": round(elapsed, 2),
        "timestamp": datetime.now().isoformat(),
    }


def _select_chunk_indices(
    all_chunks: list[dict[str, Any]],
    *,
    start_idx: int | None,
    end_idx: int | None,
    chunk_id_filter: str | None,
    chunk_ids_filter: list[str] | None,
) -> list[int] | None:
    if chunk_id_filter and chunk_ids_filter:
        print("Use only one of --chunk-id or --chunk-ids")
        return None

    if chunk_id_filter:
        indices = [
            idx for idx, chunk in enumerate(all_chunks)
            if chunk["chunk_id"] == chunk_id_filter
        ]
        if not indices:
            print(f"Chunk ID '{chunk_id_filter}' not found")
            return None
        return indices

    if chunk_ids_filter:
        wanted = set(chunk_ids_filter)
        indices = [
            idx for idx, chunk in enumerate(all_chunks)
            if chunk["chunk_id"] in wanted
        ]
        found = {all_chunks[idx]["chunk_id"] for idx in indices}
        missing = [chunk_id for chunk_id in chunk_ids_filter if chunk_id not in found]
        if missing:
            print(f"Chunk IDs not found: {', '.join(missing)}")
            return None
        return indices

    start = start_idx if start_idx is not None else 0
    end = (end_idx + 1) if end_idx is not None else len(all_chunks)
    if start < 0 or end > len(all_chunks) or start >= end:
        print(f"Invalid range: --start {start_idx} --end {end_idx}")
        return None
    return list(range(start, end))


def _collection_identity(qdrant_url, collection_name, dense_provider, dense_model, dense_base_url):
    try:
        reply = httpx.get(f"{qdrant_url.rstrip('/')}/collections/{collection_name}", timeout=8)
        info = reply.raise_for_status().json()["result"]
    except (httpx.HTTPError, KeyError, ValueError):
        return None
    seed = (info["config"].get("metadata") or {}).get("sinapi_seed")
    if seed and not seed.get("complete"):
        raise ValueError(f"Incomplete SINAPI index: {collection_name}")
    legacy_sha256 = None
    if not seed:
        # Collections created before seed metadata still need a reproducible identity.
        digest = hashlib.sha256()
        params = {"limit": 128, "with_payload": True, "with_vector": True}
        try:
            with httpx.Client(timeout=15) as client:
                while True:
                    reply = client.post(f"{qdrant_url.rstrip('/')}/collections/{collection_name}/points/scroll",
                                        json=params)
                    page = reply.raise_for_status().json()["result"]
                    for point in page["points"]:
                        digest.update(json.dumps(point, sort_keys=True, ensure_ascii=False).encode())
                        digest.update(b"\n")
                    if page["next_page_offset"] is None:
                        break
                    params["offset"] = page["next_page_offset"]
        except (httpx.HTTPError, KeyError, ValueError):
            return None
        legacy_sha256 = digest.hexdigest()
    embedding_digest = None
    if dense_provider == "ollama":
        endpoint = dense_base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        try:
            tags = httpx.get(f"{endpoint.rstrip('/')}/api/tags", timeout=8).raise_for_status().json()["models"]
            embedding_digest = next((model["digest"] for model in tags if model["name"] == dense_model), None)
        except (httpx.HTTPError, KeyError, ValueError):
            pass
    if seed and embedding_digest and seed.get("model_digest") not in (None, embedding_digest):
        raise ValueError(f"Embedding version differs from the SINAPI index: {collection_name}")
    if seed and (seed.get("model") != dense_model or seed.get("provider") != dense_provider):
        raise ValueError(f"Embedding configuration differs from the SINAPI index: {collection_name}")
    return {"seed": seed, "legacy_points_sha256": legacy_sha256,
            "vector_config": info["config"]["params"], "points_count": info["points_count"],
            "embedding_digest": embedding_digest}


def run_benchmark_chunks(
    model_key: str,
    chunks_path: str,
    gold_path: str,
    *,
    resume: bool = True,
    start_idx: int | None = None,
    end_idx: int | None = None,
    chunk_id_filter: str | None = None,
    chunk_ids_filter: list[str] | None = None,
    experiment_id: str | None = None,
    project_name: str | None = None,
    collection_name: str = DEFAULT_COLLECTION,
    qdrant_url: str = DEFAULT_QDRANT_URL,
    dense_provider: str = DEFAULT_DENSE_PROVIDER,
    dense_model: str = DEFAULT_DENSE_MODEL,
    dense_vector_size: int = DEFAULT_DENSE_VECTOR_SIZE,
    dense_base_url: str | None = None,
    dense_api_key: str | None = None,
    retrieval_mode: str = "hybrid",
    top_k: int = 20,
    top_k_values: list[int] | None = None,
    sinapi_classes: list[str] | None = None,
    disambiguation_mode: str = "llm",
    disambiguation_top_k: int = 1,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    langfuse_enabled: bool = False,
    local_trace_enabled: bool = False,
    coded_gold_only: bool = False,
    sleep_seconds: float = 10.0,
) -> None:
    if disambiguation_top_k < 1:
        raise ValueError("--disambiguation-top-k must be >= 1")
    k_values = normalize_k_values(top_k, top_k_values)
    project_name = _slugify_folder_part(project_name) or infer_project_name(chunks_path)
    experiment_id_with_reasoning = with_reasoning_suffix(experiment_id, reasoning_effort)
    experiment_ids_by_k = {
        k_value: with_k_suffix(experiment_id_with_reasoning, k_value)
        for k_value in k_values
    }
    print(f"Project name: {project_name or '(none)'}")
    print(f"Reasoning effort: {reasoning_effort or '(none)'}")
    print(f"Disambiguation top-k: {disambiguation_top_k}")
    print(f"Loading chunks from: {chunks_path}")
    all_chunks = load_chunks(chunks_path)
    print(f"Loaded {len(all_chunks)} chunks")

    print(f"Loading gold standards from: {gold_path}")
    gold_map = load_gold_standards(gold_path)
    print(f"Loaded {len(gold_map)} gold standards")

    chunk_indices = _select_chunk_indices(
        all_chunks,
        start_idx=start_idx,
        end_idx=end_idx,
        chunk_id_filter=chunk_id_filter,
        chunk_ids_filter=chunk_ids_filter,
    )
    if chunk_indices is None:
        return

    if coded_gold_only:
        before_filter = len(chunk_indices)
        chunk_indices = [
            idx for idx in chunk_indices
            if has_coded_gold(gold_map.get(all_chunks[idx]["chunk_id"]))
        ]
        print(f"Coded-gold filter: {len(chunk_indices)}/{before_filter} chunks kept")
        if not chunk_indices:
            print("No chunks with coded gold found in selected range")
            return

    arguments = locals().copy()
    settings = {key: arguments[key] for key in (
        "model_key", "temperature", "reasoning_effort", "disambiguation_mode",
        "disambiguation_top_k", "langfuse_enabled", "local_trace_enabled",
        "collection_name", "qdrant_url", "dense_provider", "dense_model",
        "dense_vector_size", "dense_base_url", "retrieval_mode", "sinapi_classes",
    )}
    settings["code_sha256"] = code_fingerprint(__file__, "semantic_baseline")
    settings["llm_config"] = resolve_llm_config(model_key, reasoning_effort)
    settings["collection_identity"] = _collection_identity(
        qdrant_url, collection_name, dense_provider, dense_model, dense_base_url,
    )
    if settings["collection_identity"] is None:
        settings["unavailable_snapshot_attempt"] = str(uuid4())
    plans = {}
    for k_value, variant in experiment_ids_by_k.items():
        folder = RESULTS_DIR / get_experiment_folder(model_key, variant, project_name)
        plans[k_value] = save_plan(
            folder, (all_chunks[idx] for idx in chunk_indices), gold_map,
            dict(settings, candidate_k=k_value), disambiguation_top_k, resume,
        )

    total = len(chunk_indices)
    completed = skipped = errors = 0
    for progress_i, global_idx in enumerate(chunk_indices):
        chunk = all_chunks[global_idx]
        chunk_id = chunk["chunk_id"]
        pending_k_values = [
            k_value
            for k_value in k_values
            if not (
                resume
                and is_completed(
                    model_key,
                    chunk_id,
                    experiment_ids_by_k[k_value],
                    project_name,
                    planned_input=plans[k_value][chunk_id],
                )
            )
        ]
        skipped += len(k_values) - len(pending_k_values)
        if not pending_k_values:
            print(f"[{progress_i + 1}/{total}] Skipping {chunk_id} (already completed)")
            continue

        print(f"\n[{progress_i + 1}/{total}] {chunk_id}")
        gold = gold_map.get(chunk_id)
        for k_value in pending_k_values:
            variant_experiment_id = experiment_ids_by_k[k_value]
            print(f"  Variant k={k_value}")
            result = run_benchmark_chunk_item(
                chunk,
                gold,
                model_key=model_key,
                experiment_id=variant_experiment_id,
                project_name=project_name,
                collection_name=collection_name,
                qdrant_url=qdrant_url,
                dense_provider=dense_provider,
                dense_model=dense_model,
                dense_vector_size=dense_vector_size,
                dense_base_url=dense_base_url,
                dense_api_key=dense_api_key,
                retrieval_mode=retrieval_mode,
                top_k=k_value,
                sinapi_classes=sinapi_classes,
                disambiguation_mode=disambiguation_mode,
                disambiguation_top_k=disambiguation_top_k,
                temperature=temperature,
                reasoning_effort=reasoning_effort,
                langfuse_enabled=langfuse_enabled,
                local_trace_enabled=local_trace_enabled,
            )
            result["experiment_fingerprint"] = plans[k_value][chunk_id]["fingerprint"]
            result["input_origin"] = plans[k_value][chunk_id]["input_origin"]
            save_result(model_key, chunk_id, result, variant_experiment_id, project_name)
            try:
                save_report(model_key, variant_experiment_id, project_name)
            except Exception as exc:
                print(f"  Could not update partial report: {exc}")

            if result["status"] == "success":
                completed += 1
                if gold:
                    eval_result = evaluate_single(result, semantic_baseline=True)
                    dis = eval_result.get("disambiguation", {})
                    dis_k = dis.get("k", disambiguation_top_k)
                    print(
                        f"  Eval: dis chunk_hit@{dis_k}="
                        f"{dis.get('chunk_hit_at_k', dis.get('chunk_hit_at_1', 0)):.2f}"
                    )
            else:
                errors += 1

        if sleep_seconds > 0 and progress_i < total - 1:
            print(f"  Sleeping {sleep_seconds:g}s before next chunk...")
            time.sleep(sleep_seconds)

    print("\nSemantic Baseline Benchmark - Summary")
    print(f"  Total chunks: {total}")
    print(f"  K values:      {k_values}")
    print(f"  Completed:    {completed}")
    print(f"  Skipped:      {skipped}")
    print(f"  Errors:       {errors}")

    try:
        for variant_experiment_id in experiment_ids_by_k.values():
            save_report(model_key, variant_experiment_id, project_name, print_summary=True)
    except Exception as exc:
        print(f"Could not generate evaluation report: {exc}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Semantic Baseline Benchmark Runner")
    parser.add_argument("--model", type=str, default=None, help=f"Model: {', '.join(list_models())}")
    parser.add_argument("--chunks", type=str, default=None)
    parser.add_argument("--gold", type=str, default=None)
    parser.add_argument("--chunk-id", type=str, default=None)
    parser.add_argument("--chunk-ids", nargs="+", default=None)
    parser.add_argument("--start", type=int, default=None)
    parser.add_argument("--end", type=int, default=None)
    parser.add_argument("--resume", action="store_true", default=True)
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--experiment-id", type=str, default="semantic-baseline")
    parser.add_argument(
        "--project-name",
        type=str,
        default=None,
        help="Nome do projeto usado no prefixo das pastas de results/traces. Se omitido, tenta inferir de --chunks.",
    )
    parser.add_argument("--collection", default=DEFAULT_COLLECTION)
    parser.add_argument("--qdrant-url", default=DEFAULT_QDRANT_URL)
    parser.add_argument("--dense-provider", default=DEFAULT_DENSE_PROVIDER)
    parser.add_argument("--dense-model", default=DEFAULT_DENSE_MODEL)
    parser.add_argument("--dense-vector-size", type=int, default=DEFAULT_DENSE_VECTOR_SIZE)
    parser.add_argument("--dense-base-url", default=None)
    parser.add_argument("--dense-api-key", default=None)
    parser.add_argument("--retrieval-mode", choices=["dense", "sparse", "hybrid"], default="hybrid")
    parser.add_argument("--top-k", type=int, default=20)
    parser.add_argument(
        "--top-k-values",
        nargs="+",
        type=int,
        default=None,
        help="Executa múltiplas variações de top-k reaproveitando a recuperação inicial, ex.: 5 10 15.",
    )
    parser.add_argument(
        "--disambiguation-mode",
        choices=["llm", "rank"],
        default="llm",
        help="llm usa reranking final; rank usa os primeiros candidatos recuperados.",
    )
    parser.add_argument(
        "--disambiguation-top-k",
        type=int,
        default=1,
        help="Número máximo de serviços SINAPI retornados pela desambiguação final.",
    )
    parser.add_argument(
        "--sinapi-classes",
        nargs="+",
        default=None,
        help="Filtra candidatos pela metadata classe_sinapi, ex.: INHI INEL.",
    )
    parser.add_argument("--temperature", type=float, default=0)
    parser.add_argument(
        "--reasoning-effort",
        choices=["none", "off", "false", "on", "true", "minimal", "low", "medium", "high"],
        default=None,
    )
    parser.add_argument("--langfuse", action="store_true")
    parser.add_argument(
        "--local-trace",
        action="store_true",
        help="Salva retrieval, prompt e saída em src/semantic_baseline/traces.",
    )
    parser.add_argument(
        "--coded-gold-only",
        action="store_true",
        help="Executa apenas chunks com pelo menos um gold_disambiguation.code.",
    )
    parser.add_argument(
        "--sleep-seconds",
        type=float,
        default=10.0,
        help="Pausa entre chunks processados para reduzir risco de rate limit. Use 0 para desativar.",
    )
    parser.add_argument("--list-models", action="store_true")
    args = parser.parse_args()

    if args.list_models:
        for key in list_models():
            print(key)
        return
    if not args.model:
        print("Specify --model or --list-models")
        return
    if not args.chunks or not args.gold:
        print("Specify --chunks and --gold, or use --list-models")
        return

    run_benchmark_chunks(
        args.model,
        args.chunks,
        args.gold,
        resume=not args.no_resume,
        start_idx=args.start,
        end_idx=args.end,
        chunk_id_filter=args.chunk_id,
        chunk_ids_filter=args.chunk_ids,
        experiment_id=args.experiment_id,
        project_name=args.project_name,
        collection_name=args.collection,
        qdrant_url=args.qdrant_url,
        dense_provider=args.dense_provider,
        dense_model=args.dense_model,
        dense_vector_size=args.dense_vector_size,
        dense_base_url=args.dense_base_url,
        dense_api_key=args.dense_api_key,
        retrieval_mode=args.retrieval_mode,
        top_k=args.top_k,
        top_k_values=args.top_k_values,
        sinapi_classes=args.sinapi_classes,
        disambiguation_mode=args.disambiguation_mode,
        disambiguation_top_k=args.disambiguation_top_k,
        temperature=args.temperature,
        reasoning_effort=args.reasoning_effort,
        langfuse_enabled=args.langfuse,
        local_trace_enabled=args.local_trace,
        coded_gold_only=args.coded_gold_only,
        sleep_seconds=args.sleep_seconds,
    )


if __name__ == "__main__":
    main()
