"""Persistence and planned-service reporting shared by both benchmark runners."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from evaluation_kg.service_decisions import summarize_service_decisions


def atomic_json(path, value, *, with_digest=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        digest = digest_file(temporary) if with_digest else None
        os.replace(temporary, path)
        return digest
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)



def atomic_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_result(path):
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return result if isinstance(result, dict) else None


def digest_file(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def trace_reference_valid(result, *, require_legacy_path=False, result_path=None, condition=None, evidence_out=None):
    if condition is not None:
        from evaluation_kg.campaign_integrity import validate_evidence

        try:
            evidence = validate_evidence(result, result_path, condition)
            if evidence_out is not None:
                evidence_out.update(evidence)
        except (OSError, ValueError, EOFError, IndexError, TypeError, KeyError, AttributeError):
            return False
        return True
    trace = result.get("trace")
    if trace is None:
        return True
    if not isinstance(trace, dict):
        return False
    if "sha256" in trace:
        path = trace.get("path")
        expected = trace["sha256"]
        if trace.get("write_error") or not isinstance(path, str) or not path or not isinstance(expected, str):
            return False
        try:
            return Path(path).is_file() and digest_file(path) == expected
        except (OSError, ValueError):
            return False
    if require_legacy_path:
        path = trace.get("path")
        return not trace.get("write_error") and (
            not trace.get("enabled") or isinstance(path, str) and Path(path).is_file()
        )
    return True


def code_fingerprint(source, method):
    root = Path(source).resolve().parents[1]
    files = [Path(source), root / "config/models.py", root / "disambiguation_prompt_common.py",
             root / "chain_kg/pipeline.py", root / "decision_audit.py", root / "selection_schema.py"]
    if method == "chain_kg":
        files.append(root / "retrieval_audit.py")
        files.extend(root / "chain_kg" / name for name in (
            "kg_store.py", "graphdb_store.py", "iri.py", "group_context.py", "catalog_dimensions.py",
        ))
    else:
        files.extend([root / "retrieval_audit.py", root / "baseline_audit.py"])
        files.extend(root / name for name in (
            "semantic_baseline/pipeline.py", "semantic_baseline/prompts.py", "sinapi/qdrant_simple.py",
            "sinapi/embeddings_factory.py",
        ))
    return {str(path.relative_to(root)): digest_file(path) for path in files}


def plan_inputs(chunks, gold_map, settings):
    inputs = {}
    for chunk in chunks:
        key = chunk["chunk_id"]
        if key in inputs:
            raise ValueError(f"Duplicate planned chunk: {key}")
        gold = gold_map.get(key)
        data = json.dumps([chunk, gold, settings], sort_keys=True, ensure_ascii=False, default=str)
        inputs[key] = {
            "fingerprint": hashlib.sha256(data.encode()).hexdigest(),
            "input_origin": chunk.get("input_origin"),
            "gold_items": (gold or {}).get("gold_items"),
        }
        if settings.get("campaign_id"):
            inputs[key]["condition"] = {
                "campaign_id": settings["campaign_id"],
                "model_slug": settings["model_slug"],
                "model_key": settings["modelo"]["model_key"],
                "method": settings["arm"],
                "k": settings["candidate_k"],
            }
    return inputs


def save_plan(folder, chunks, gold_map, settings, final_top_k, resume):
    path = folder / "manifest.json"
    previous = read_result(path) if resume else None
    attempt = previous.get("attempt") if previous else None
    if not resume:
        attempt = str(uuid4())
    inputs = plan_inputs(chunks, gold_map, dict(settings, attempt=attempt))
    atomic_json(path, {"inputs": inputs, "final_top_k": final_top_k,
                       "settings": settings, "attempt": attempt})
    return inputs


def current_result(path, identifier, plan, *, evidence_out=None):
    result = read_result(path)
    if (result and result.get("chunk_id") == identifier
            and result.get("experiment_fingerprint") == plan["fingerprint"]
            and result.get("gold_items") == plan["gold_items"]
            and isinstance(result.get("pipeline_result"), list)
            and result.get("status") in ("success", "error")
            and (plan.get("condition") is None or result.get("condition") == plan["condition"])
            and trace_reference_valid(result, require_legacy_path=True, result_path=path,
                                      condition=plan.get("condition"), evidence_out=evidence_out)):
        return result
    return None


def report_inputs(folder, plan):
    rows = {}
    for identifier, entry in plan.items():
        row = current_result(folder / f"{identifier}.json", identifier, entry)
        if row is not None:
            rows[identifier] = row
    return rows


def add_planned_summary(report, plan, rows, final_top_k):
    report["planned_queries"] = len(plan)
    report["missing_queries"] = len(plan) - len(rows)
    report["execution_errors"] = sum(row["status"] == "error" for row in rows.values())
    if final_top_k != 1:
        return
    gold = {key: item["gold_items"] for key, item in plan.items()
            if isinstance(item["gold_items"], list) and len(item["gold_items"]) == 1
            and isinstance(item["gold_items"][0], dict)
            and item["gold_items"][0].get("gold_disambiguation")}
    selected = [row for key, row in rows.items() if key in gold]
    report["service_decisions"] = summarize_service_decisions(selected, gold)
    report["service_decisions_by_origin"] = {}
    for origin in sorted({plan[key]["input_origin"] or "unknown" for key in gold}):
        refs = {key: items for key, items in gold.items()
                if (plan[key]["input_origin"] or "unknown") == origin}
        report["service_decisions_by_origin"][origin] = summarize_service_decisions(
            [row for key, row in rows.items() if key in refs], refs,
        )["summary"]
