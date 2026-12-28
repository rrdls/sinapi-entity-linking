#!/usr/bin/env python3
"""Benchmark runner for the KG-based chain."""

from __future__ import annotations

import argparse
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from requests.exceptions import RequestException

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from chain_kg.graphdb_store import (  # noqa: E402
    DEFAULT_CHAIN_KG_QUERY_ENDPOINT, GraphDBKGStore, GraphDBPreflightError,
)
from chain_kg.diagnose_results import build_diagnostic_report  # noqa: E402
from decision_audit import KG_STAGES  # noqa: E402
from src.retrieval_audit import audit_run  # noqa: E402
from chain_kg.pipeline import (  # noqa: E402
    DEFAULT_CADERNO_TOP_K,
    DEFAULT_COMPONENT_TOP_K,
    DEFAULT_FUNCTIONAL_GROUP_TOP_K,
    LocalTraceRecorder,
    run_pipeline_variants_with_usage,
    run_pipeline_with_usage,
)
from config.models import list_models, resolve_llm_config  # noqa: E402
from disambiguation_prompt_common import service_input_context  # noqa: E402
from evidence_persistence import persistence_failed
from evaluation_kg.benchmark_artifacts import (  # noqa: E402
    atomic_json, code_fingerprint, current_result,
    read_result, save_plan,
)
from dataset.chunk_loader import has_coded_gold, load_chunks, load_gold_standards  # noqa: E402
from evaluation_kg.evaluator import evaluate_experiment, evaluate_single, print_report  # noqa: E402


BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"
TRACES_DIR = BASE_DIR / "traces"
RETRIEVAL_AUDIT_DIR: Path | None = None


def _run_error(exc: Exception, kg_provenance: dict[str, Any], graphdb_endpoint: str) -> str:
    message = str(exc)
    if kg_provenance.get("graphdb_endpoint_redacted"):
        endpoint = kg_provenance["graphdb_endpoint"] or "[GraphDB endpoint]"
        if isinstance(exc, RequestException):
            status = f" HTTP {exc.response.status_code}" if exc.response is not None else ""
            return f"{type(exc).__name__}{status} at {endpoint}"
        message = message.replace(graphdb_endpoint, endpoint)
    return message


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


def get_result_path(
    model_key: str,
    query_id: str,
    experiment_id: str | None = None,
    project_name: str | None = None,
) -> Path:
    output_dir = RESULTS_DIR / get_experiment_folder(model_key, experiment_id, project_name)
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir / f"{query_id}.json"


def with_k_suffix(experiment_id: str | None, k_value: int) -> str:
    base = experiment_id or "chain-kg"
    suffix = f"k{k_value}"
    return base if base.endswith(f"-{suffix}") else f"{base}-{suffix}"


def with_reasoning_suffix(experiment_id: str | None, reasoning_effort: str | None) -> str | None:
    if not reasoning_effort:
        return experiment_id
    base = experiment_id or "chain-kg"
    suffix = f"reasoning-{_slugify_folder_part(reasoning_effort)}"
    return base if base.endswith(f"-{suffix}") else f"{base}-{suffix}"


def normalize_k_values(primary_k: int, values: list[int] | None) -> list[int]:
    raw_values = values if values else [primary_k]
    normalized = sorted({int(value) for value in raw_values if int(value) > 0})
    if not normalized:
        raise ValueError("At least one positive limit-candidates value is required")
    return normalized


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
    result: dict,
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
    report = evaluate_experiment(results_path)
    if print_summary:
        print_report(report)
    report_path = results_path / "report.json"
    atomic_json(report_path, report)
    print(f"Report saved to: {report_path}")

    analysis_report = build_diagnostic_report(results_path, evaluation=report)
    analysis_path = results_path / "analysis_report.json"
    atomic_json(analysis_path, analysis_report)
    print(f"Analysis report saved to: {analysis_path}")


def run_benchmark_chunk_item(
    chunk: dict,
    gold: dict | None,
    *,
    model_key: str,
    experiment_id: str | None,
    project_name: str | None,
    graphdb_endpoint: str,
    kg_provenance: dict[str, Any],
    limit_candidates: int,
    functional_group_top_k: int | None,
    caderno_top_k: int | None,
    component_top_k: int | None,
    allowed_sinapi_classes: list[str] | None,
    temperature: float,
    reasoning_effort: str | None,
    disambiguation_mode: str,
    disambiguation_top_k: int,
    langfuse_enabled: bool,
    local_trace_enabled: bool,
) -> dict:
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
                **kg_provenance,
                "limit_candidates": limit_candidates,
                "functional_group_top_k": functional_group_top_k,
                "caderno_top_k": caderno_top_k,
                "component_top_k": component_top_k,
                "candidate_limit_mode": "global",
                "allowed_sinapi_classes": allowed_sinapi_classes,
                "temperature": temperature,
                "reasoning_effort": reasoning_effort,
                "llm_config": llm_config,
                "disambiguation_mode": disambiguation_mode,
                "disambiguation_top_k": disambiguation_top_k,
            },
        )
    try:
        with service_input_context(chunk_text):
            pipeline_output = run_pipeline_with_usage(
                chunk_text,
                model_key=model_key,
                graphdb_endpoint=graphdb_endpoint,
                limit_candidates=limit_candidates,
                functional_group_top_k=functional_group_top_k,
                caderno_top_k=caderno_top_k,
                component_top_k=component_top_k,
                allowed_sinapi_classes=allowed_sinapi_classes,
                temperature=temperature,
                reasoning_effort=reasoning_effort,
                disambiguation_mode=disambiguation_mode,
                disambiguation_top_k=disambiguation_top_k,
                langfuse_enabled=langfuse_enabled,
                trace_recorder=trace_recorder,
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
        error = _run_error(exc, kg_provenance, graphdb_endpoint)
        if trace_recorder is not None:
            trace_recorder.mark_remaining(KG_STAGES, "interrupcao_do_processamento")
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
    has_extraction = len(pipeline_result) > 0
    gold_items = gold.get("gold_items") if gold else None
    has_gold = bool(gold_items)

    return {
        "chunk_id": chunk_id,
        "page": chunk.get("page"),
        "source_name": chunk.get("source_name"),
        "source_type": chunk.get("source_type"),
        "project_name": project_name,
        "dedup_key": chunk.get("dedup_key"),
        "project_sources": chunk.get("project_sources"),
        "model_key": model_key,
        **kg_provenance,
        "limit_candidates": limit_candidates,
        "functional_group_top_k": functional_group_top_k,
        "caderno_top_k": caderno_top_k,
        "component_top_k": component_top_k,
        "candidate_limit_mode": "global",
        "allowed_sinapi_classes": allowed_sinapi_classes,
        "temperature": temperature,
        "reasoning_effort": reasoning_effort,
        "llm_config": llm_config,
        "disambiguation_mode": disambiguation_mode,
        "disambiguation_top_k": disambiguation_top_k,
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


def run_benchmark_chunk_item_variants(
    chunk: dict,
    gold: dict | None,
    *,
    model_key: str,
    experiment_ids_by_limit: dict[int, str],
    project_name: str | None,
    graphdb_endpoint: str,
    kg_provenance: dict[str, Any],
    limit_candidates_values: list[int],
    functional_group_top_k: int | None,
    caderno_top_k: int | None,
    component_top_k: int | None,
    allowed_sinapi_classes: list[str] | None,
    temperature: float,
    reasoning_effort: str | None,
    disambiguation_mode: str,
    disambiguation_top_k: int,
    langfuse_enabled: bool,
    local_trace_enabled: bool,
) -> dict[int, dict[str, Any]]:
    chunk_id = chunk["chunk_id"]
    chunk_text = chunk["text"]
    llm_config = resolve_llm_config(model_key, reasoning_effort)
    print(f"  Processing chunk once for limits: {limit_candidates_values}")

    start_time = time.time()
    trace_recorders_by_limit: dict[int, LocalTraceRecorder] = {}
    if local_trace_enabled:
        for limit_candidates in limit_candidates_values:
            experiment_id = experiment_ids_by_limit[limit_candidates]
            trace_path = get_trace_path(model_key, chunk_id, experiment_id, project_name)
            trace_recorders_by_limit[limit_candidates] = LocalTraceRecorder(
                trace_id=f"{get_experiment_folder(model_key, experiment_id, project_name)}:{chunk_id}",
                trace_path=trace_path,
                retrieval_root=RETRIEVAL_AUDIT_DIR or TRACES_DIR.parent / "retrieval-audit",
                metadata={
                    "chunk_id": chunk_id,
                    "project_name": project_name,
                    "model_key": model_key,
                    **kg_provenance,
                    "limit_candidates": limit_candidates,
                    "functional_group_top_k": functional_group_top_k,
                    "caderno_top_k": caderno_top_k,
                    "component_top_k": component_top_k,
                    "candidate_limit_mode": "global",
                    "allowed_sinapi_classes": allowed_sinapi_classes,
                    "temperature": temperature,
                    "reasoning_effort": reasoning_effort,
                    "llm_config": llm_config,
                    "disambiguation_mode": disambiguation_mode,
                    "disambiguation_top_k": disambiguation_top_k,
                },
            )

    token_usage_default = {"totals": None, "calls": [], "call_count": 0, "calls_with_usage": 0}
    try:
        with service_input_context(chunk_text):
            outputs_by_limit = run_pipeline_variants_with_usage(
                chunk_text,
                model_key=model_key,
                graphdb_endpoint=graphdb_endpoint,
                limit_candidates_values=limit_candidates_values,
                functional_group_top_k=functional_group_top_k,
                caderno_top_k=caderno_top_k,
                component_top_k=component_top_k,
                allowed_sinapi_classes=allowed_sinapi_classes,
                temperature=temperature,
                reasoning_effort=reasoning_effort,
                disambiguation_mode=disambiguation_mode,
                disambiguation_top_k=disambiguation_top_k,
                langfuse_enabled=langfuse_enabled,
                trace_recorders_by_limit=trace_recorders_by_limit if local_trace_enabled else None,
            )
        status_by_limit = {limit: "success" for limit in limit_candidates_values}
        error_by_limit = {limit: None for limit in limit_candidates_values}
    except Exception as exc:
        error = _run_error(exc, kg_provenance, graphdb_endpoint)
        outputs_by_limit = {
            limit: {
                "pipeline_result": [],
                "token_usage": getattr(exc, "token_usage", token_usage_default),
                "pipeline_metadata": {},
            }
            for limit in limit_candidates_values
        }
        prefix = next(iter(trace_recorders_by_limit.values()), None)
        shared_steps = [
            step for step in prefix.steps if step["step"] in KG_STAGES[:-1]
        ] if prefix is not None else []
        for recorder in trace_recorders_by_limit.values():
            if not recorder.steps:
                recorder.steps = list(shared_steps)
            recorder.mark_remaining(KG_STAGES, "interrupcao_do_processamento")
        status_by_limit = {limit: "error" for limit in limit_candidates_values}
        error_by_limit = {limit: error for limit in limit_candidates_values}
        print(f"  ERROR: {error}")

    elapsed = time.time() - start_time
    gold_items = gold.get("gold_items") if gold else None
    has_gold = bool(gold_items)
    results_by_limit: dict[int, dict[str, Any]] = {}

    for limit_candidates in limit_candidates_values:
        trace = {"enabled": False}
        trace_recorder = trace_recorders_by_limit.get(limit_candidates)
        if trace_recorder is not None:
            try:
                trace_recorder.write(
                    status=status_by_limit[limit_candidates],
                    error=error_by_limit[limit_candidates],
                )
                trace = trace_recorder.result_ref()
            except Exception as trace_exc:
                persistence_failed()
                trace = {
                    "enabled": True,
                    "trace_id": trace_recorder.trace_id,
                    "path": str(trace_recorder.trace_path),
                    "write_error": str(trace_exc),
                }

        output = outputs_by_limit[limit_candidates]
        pipeline_result = output.get("pipeline_result") or []
        results_by_limit[limit_candidates] = {
            "chunk_id": chunk_id,
            "page": chunk.get("page"),
            "source_name": chunk.get("source_name"),
            "source_type": chunk.get("source_type"),
            "project_name": project_name,
            "dedup_key": chunk.get("dedup_key"),
            "project_sources": chunk.get("project_sources"),
            "model_key": model_key,
            **kg_provenance,
            "limit_candidates": limit_candidates,
            "functional_group_top_k": functional_group_top_k,
            "caderno_top_k": caderno_top_k,
            "component_top_k": component_top_k,
            "candidate_limit_mode": "global",
            "allowed_sinapi_classes": allowed_sinapi_classes,
            "temperature": temperature,
            "reasoning_effort": reasoning_effort,
            "llm_config": llm_config,
            "disambiguation_mode": disambiguation_mode,
            "disambiguation_top_k": disambiguation_top_k,
            "langfuse_enabled": langfuse_enabled,
            "local_trace_enabled": local_trace_enabled,
            "trace": trace,
            "status": status_by_limit[limit_candidates],
            "error": error_by_limit[limit_candidates],
            "has_gold": has_gold,
            "has_extraction": bool(pipeline_result),
            "gold_items": gold_items,
            "pipeline_result": pipeline_result,
            "pipeline_metadata": output.get("pipeline_metadata") or {},
            "token_usage": output.get("token_usage") or token_usage_default,
            "elapsed_seconds": round(elapsed, 2),
            "timestamp": datetime.now().isoformat(),
        }

    return results_by_limit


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
    graphdb_endpoint: str = DEFAULT_CHAIN_KG_QUERY_ENDPOINT,
    limit_candidates: int = 20,
    limit_candidates_values: list[int] | None = None,
    functional_group_top_k: int | None = DEFAULT_FUNCTIONAL_GROUP_TOP_K,
    caderno_top_k: int | None = DEFAULT_CADERNO_TOP_K,
    component_top_k: int | None = DEFAULT_COMPONENT_TOP_K,
    allowed_sinapi_classes: list[str] | None = None,
    temperature: float = 0,
    reasoning_effort: str | None = None,
    disambiguation_mode: str = "llm",
    disambiguation_top_k: int = 1,
    langfuse_enabled: bool = False,
    local_trace_enabled: bool = False,
    coded_gold_only: bool = False,
    sleep_seconds: float = 10.0,
) -> None:
    if functional_group_top_k is not None and functional_group_top_k < 1:
        raise ValueError("--functional-group-top-k must be >= 1")
    if caderno_top_k is not None and caderno_top_k < 1:
        raise ValueError("--caderno-top-k must be >= 1")
    if component_top_k is not None and component_top_k < 1:
        raise ValueError("--component-top-k must be >= 1")
    if disambiguation_top_k < 1:
        raise ValueError("--disambiguation-top-k must be >= 1")
    k_values = normalize_k_values(limit_candidates, limit_candidates_values)
    project_name = _slugify_folder_part(project_name) or infer_project_name(chunks_path)
    experiment_id_with_reasoning = with_reasoning_suffix(experiment_id, reasoning_effort)
    experiment_ids_by_k = {
        k_value: with_k_suffix(experiment_id_with_reasoning, k_value)
        for k_value in k_values
    }
    print(f"Project name: {project_name or '(none)'}")
    print(f"Reasoning effort: {reasoning_effort or '(none)'}")
    print(f"Functional group top-k: {functional_group_top_k}")
    print(f"Caderno top-k: {caderno_top_k}")
    print(f"Component top-k: {component_top_k}")
    print(f"Disambiguation top-k: {disambiguation_top_k}")
    print("Candidate limit mode: global")
    print(f"Loading chunks from: {chunks_path}")
    all_chunks = load_chunks(chunks_path)
    print(f"Loaded {len(all_chunks)} chunks")

    print(f"Loading gold standards from: {gold_path}")
    gold_map = load_gold_standards(gold_path)
    print(f"Loaded {len(gold_map)} gold standards")

    if chunk_id_filter and chunk_ids_filter:
        print("Use only one of --chunk-id or --chunk-ids")
        return

    if chunk_id_filter:
        chunk_indices = [
            idx for idx, chunk in enumerate(all_chunks)
            if chunk["chunk_id"] == chunk_id_filter
        ]
        if not chunk_indices:
            print(f"Chunk ID '{chunk_id_filter}' not found in {chunks_path}")
            return
    elif chunk_ids_filter:
        wanted_chunk_ids = set(chunk_ids_filter)
        chunk_indices = [
            idx for idx, chunk in enumerate(all_chunks)
            if chunk["chunk_id"] in wanted_chunk_ids
        ]
        found_chunk_ids = {all_chunks[idx]["chunk_id"] for idx in chunk_indices}
        missing_chunk_ids = [chunk_id for chunk_id in chunk_ids_filter if chunk_id not in found_chunk_ids]
        if missing_chunk_ids:
            print(f"Chunk IDs not found in {chunks_path}: {', '.join(missing_chunk_ids)}")
            return
    else:
        start = start_idx if start_idx is not None else 0
        end = (end_idx + 1) if end_idx is not None else len(all_chunks)
        if start < 0 or end > len(all_chunks) or start >= end:
            print(f"Invalid range: --start {start_idx} --end {end_idx}")
            return
        chunk_indices = list(range(start, end))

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
        "functional_group_top_k",
        "caderno_top_k", "component_top_k", "allowed_sinapi_classes",
    )}
    settings["code_sha256"] = code_fingerprint(__file__, "chain_kg")
    settings["llm_config"] = resolve_llm_config(model_key, reasoning_effort)
    root = RETRIEVAL_AUDIT_DIR or TRACES_DIR.parent / "retrieval-audit"
    if local_trace_enabled:
        with audit_run(root, stage="benchmark_graph_preflight", model=model_key):
            kg_provenance = GraphDBKGStore(graphdb_endpoint).snapshot_provenance(allowed_sinapi_classes)
    else:
        kg_provenance = GraphDBKGStore(graphdb_endpoint).snapshot_provenance(allowed_sinapi_classes)
    settings.update(kg_provenance)
    if kg_provenance["graphdb_endpoint_redacted"]:
        # Omitting the private URL fields must not make different destinations
        # share results under the same public endpoint.
        settings["redacted_endpoint_attempt"] = str(uuid4())
    folders = {
        k_value: get_experiment_folder(model_key, variant, project_name)
        for k_value, variant in experiment_ids_by_k.items()
    }
    for name in folders.values():
        folder = RESULTS_DIR / name
        previous = read_result(folder / "manifest.json") or {}
        previous_settings = previous.get("settings")
        has_artifacts = any(folder.glob("*.json")) or any((TRACES_DIR / name).glob("*.json"))
        if has_artifacts and not (
            isinstance(previous_settings, dict) and previous_settings.get("kg_snapshot_sha256")
        ):
            raise FileExistsError(
                f"A execução {name} contém artefatos anteriores sem identidade de snapshot. "
                "Use outro --experiment-id para preservá-los."
            )
    plans = {
        k_value: save_plan(
            RESULTS_DIR / name, (all_chunks[idx] for idx in chunk_indices), gold_map,
            dict(settings, candidate_k=k_value), disambiguation_top_k, resume,
        )
        for k_value, name in folders.items()
    }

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
        if len(pending_k_values) == 1:
            k_value = pending_k_values[0]
            variant_experiment_id = experiment_ids_by_k[k_value]
            result = run_benchmark_chunk_item(
                chunk,
                gold,
                model_key=model_key,
                experiment_id=variant_experiment_id,
                project_name=project_name,
                graphdb_endpoint=graphdb_endpoint,
                kg_provenance=kg_provenance,
                limit_candidates=k_value,
                functional_group_top_k=functional_group_top_k,
                caderno_top_k=caderno_top_k,
                component_top_k=component_top_k,
                allowed_sinapi_classes=allowed_sinapi_classes,
                temperature=temperature,
                reasoning_effort=reasoning_effort,
                disambiguation_mode=disambiguation_mode,
                disambiguation_top_k=disambiguation_top_k,
                langfuse_enabled=langfuse_enabled,
                local_trace_enabled=local_trace_enabled,
            )
            results_by_k = {k_value: result}
        else:
            results_by_k = run_benchmark_chunk_item_variants(
                chunk,
                gold,
                model_key=model_key,
                experiment_ids_by_limit=experiment_ids_by_k,
                project_name=project_name,
                graphdb_endpoint=graphdb_endpoint,
                kg_provenance=kg_provenance,
                limit_candidates_values=pending_k_values,
                functional_group_top_k=functional_group_top_k,
                caderno_top_k=caderno_top_k,
                component_top_k=component_top_k,
                allowed_sinapi_classes=allowed_sinapi_classes,
                temperature=temperature,
                reasoning_effort=reasoning_effort,
                disambiguation_mode=disambiguation_mode,
                disambiguation_top_k=disambiguation_top_k,
                langfuse_enabled=langfuse_enabled,
                local_trace_enabled=local_trace_enabled,
            )

        for k_value, result in results_by_k.items():
            variant_experiment_id = experiment_ids_by_k[k_value]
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
                    eval_result = evaluate_single(result)
                    component = eval_result.get("component", {})
                    dis = eval_result.get("disambiguation", {})
                    dis_k = dis.get("k", disambiguation_top_k)
                    print(
                        f"  Eval k={k_value}: component F1={component.get('f1', 0):.2f} | "
                        f"dis chunk_hit@{dis_k}={dis.get('chunk_hit_at_k', dis.get('chunk_hit_at_1', 0)):.2f}"
                    )
            else:
                errors += 1

        if sleep_seconds > 0 and progress_i < total - 1:
            print(f"  Sleeping {sleep_seconds:g}s before next chunk...")
            time.sleep(sleep_seconds)

    print("\nChain KG Benchmark - Summary")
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
    parser = argparse.ArgumentParser(description="Chain KG Benchmark Runner")
    parser.add_argument("--model", type=str, default=None, help=f"Model: {', '.join(list_models())}")
    parser.add_argument("--chunks", type=str, default=None)
    parser.add_argument("--gold", type=str, default=None)
    parser.add_argument("--chunk-id", type=str, default=None)
    parser.add_argument("--chunk-ids", nargs="+", default=None)
    parser.add_argument("--start", type=int, default=None)
    parser.add_argument("--end", type=int, default=None)
    parser.add_argument("--resume", action="store_true", default=True)
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--experiment-id", type=str, default="chain-kg")
    parser.add_argument(
        "--project-name",
        type=str,
        default=None,
        help="Nome do projeto usado no prefixo das pastas de results/traces. Se omitido, tenta inferir de --chunks.",
    )
    parser.add_argument("--graphdb-endpoint", type=str, default=DEFAULT_CHAIN_KG_QUERY_ENDPOINT)
    parser.add_argument("--limit-candidates", type=int, default=20)
    parser.add_argument(
        "--limit-candidates-values",
        nargs="+",
        type=int,
        default=None,
        help="Executa múltiplas variações de limit-candidates reaproveitando as etapas antes do retrieval, ex.: 5 10 15.",
    )
    parser.add_argument(
        "--component-top-k",
        type=int,
        default=DEFAULT_COMPONENT_TOP_K,
        help="Limite opcional de caminhos de componente; omitido mantém todos os válidos selecionados. O limite de candidatos continua global.",
    )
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
        "--sinapi-classes",
        nargs="+",
        default=None,
        help="Restringe a classificação às classes SINAPI informadas, ex.: INEL INHI PINT.",
    )
    parser.add_argument("--temperature", type=float, default=0)
    parser.add_argument(
        "--reasoning-effort",
        choices=["none", "off", "false", "on", "true","minimal", "low", "medium", "high"],
        default=None,
    )
    parser.add_argument(
        "--disambiguation-mode",
        choices=["llm", "rank"],
        default="llm",
        help="llm usa a etapa final de desambiguação; rank usa os primeiros candidatos recuperados.",
    )
    parser.add_argument(
        "--disambiguation-top-k",
        type=int,
        default=1,
        help="Número máximo de serviços SINAPI retornados pela desambiguação final.",
    )
    parser.add_argument("--langfuse", action="store_true", help="Habilita tracing Langfuse")
    parser.add_argument(
        "--local-trace",
        action="store_true",
        help="Salva prompts, saídas e erros por etapa em src/chain_kg/traces.",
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

    try:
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
            graphdb_endpoint=args.graphdb_endpoint,
            limit_candidates=args.limit_candidates,
            limit_candidates_values=args.limit_candidates_values,
            functional_group_top_k=args.functional_group_top_k,
            caderno_top_k=args.caderno_top_k,
            component_top_k=args.component_top_k,
            allowed_sinapi_classes=args.sinapi_classes,
            temperature=args.temperature,
            reasoning_effort=args.reasoning_effort,
            disambiguation_mode=args.disambiguation_mode,
            disambiguation_top_k=args.disambiguation_top_k,
            langfuse_enabled=args.langfuse,
            local_trace_enabled=args.local_trace,
            coded_gold_only=args.coded_gold_only,
            sleep_seconds=args.sleep_seconds,
        )
    except (GraphDBPreflightError, FileExistsError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
