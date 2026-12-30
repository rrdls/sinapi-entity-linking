"""Valida as 160 condições do lote piloto a partir dos artefatos já gravados."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median
from time import monotonic
import unicodedata

from apurar_nova_campanha import individual, iter_condition
from apurar_consumo_fisico import measure
from evaluation_kg.benchmark_artifacts import atomic_bytes, current_result, digest_file
from evaluation_kg.campaign_consumption import attributed_usage, consumption
from evaluation_kg.campaign_freeze import DEFINITIVE_INPUTS, DEFINITIVE_SOURCE, LIMITS, METHODS, PILOT_SERVICES, codes, read_fixture, read_json
from evaluation_kg.campaign_integrity import receipt_inventory

MODELS = frozenset({"gemini", "nano", "qwen", "inkling"})


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def diagnostic_indicators(decision, text):
    if decision.get("diagnostic_applicable") is False:
        return {}
    diagnostic = decision.get("diagnostic")
    issues = decision.get("diagnostic_issues", [])
    reasons = {issue["reason"] for issue in issues}
    selection = decision.get("selection", {})
    statuses = {"eligible": 1, "present": int(diagnostic is not None),
                "missing": int(diagnostic is None), "formally_valid": 0}
    if diagnostic is None:
        return statuses
    statuses["formally_valid"] = int(not reasons - {
        "justificativa_geral_ausente", "referencia_diagnostica_nao_oferecida",
    })
    statuses["incomplete_or_inconsistent"] = int(bool(reasons))
    statuses["inconsistent_references"] = int(bool(reasons & {
        "referencia_diagnostica_nao_oferecida", "referencia_a_alternativa_indicada",
    }))
    if not isinstance(diagnostic, dict):
        return statuses
    assessments = diagnostic.get("motivos_de_nao_selecao", diagnostic.get("avaliacoes"))
    if "justificativa_geral" in diagnostic:
        justification = diagnostic["justificativa_geral"]
        statuses["general_reason_nonempty"] = int(isinstance(justification, str) and bool(justification.strip()))
    excerpts = []
    if isinstance(assessments, list):
        justification = diagnostic.get("motivo_da_selecao_vazia", diagnostic.get("justificativa"))
        statuses["general_reason_nonempty"] = int(isinstance(justification, str) and bool(justification.strip()))
        statuses["options_offered"] = len(selection.get("offered", []))
        statuses["options_without_individual_assessment"] = len(selection.get("without_individual_assessment", []))
        references = []
        for assessment in assessments:
            if not isinstance(assessment, dict):
                continue
            reason = assessment.get("motivo")
            declared_refs = assessment.get("referencias")
            for reference in declared_refs if isinstance(declared_refs, list) else []:
                references.append(reference)
                if (isinstance(reason, str) and reason.strip() and assessment.get("categoria") != "nao_individualizada"
                        and reference in selection.get("offered", [])):
                    statuses["references_with_individualized_reason"] = statuses.get("references_with_individualized_reason", 0) + 1
            if isinstance(assessment.get("evidencias"), list):
                excerpts.extend(assessment["evidencias"])
        statuses["references_declared"] = len(references)
        statuses["references_admissible"] = sum(ref in selection.get("offered", []) for ref in references)
    for group in ("indicacoes", "caracteristicas_sem_par_admissivel"):
        values = diagnostic.get(group)
        if isinstance(values, list):
            excerpts.extend(item.get("trecho") for item in values if isinstance(item, dict))
    excerpts = [normalized(excerpt) for excerpt in excerpts if isinstance(excerpt, str) and normalized(excerpt)]
    statuses["textual_evidence"] = len(excerpts)
    statuses["localized_evidence"] = sum(excerpt in normalized(text) for excerpt in excerpts)
    return statuses


def validate_pilot(campaign, frozen, chunks, gold):
    started = monotonic()
    selected = {entry["service_id"] for entry in frozen["controlled_batch_proposal"]}
    if selected != PILOT_SERVICES or not selected <= chunks.keys():
        raise ValueError("Serviços do piloto divergem do lote planejado")
    if (set(frozen["settings"]["modelos"]) != MODELS or set(frozen["settings"]["metodos"]) != set(METHODS)
            or tuple(frozen["settings"]["k"]) != LIMITS):
        raise ValueError("Delineamento do piloto divergente")
    expected_keys = {(model, k, arm, identifier) for model in MODELS for k in LIMITS
                     for arm in METHODS for identifier in selected}
    attempts, seen, state, operation_times = {}, set(), Counter(), defaultdict(list)
    outcomes = Counter()
    rows_by_method = defaultdict(list)
    diag_by_stage = defaultdict(Counter)
    seen_calls = set()
    for key, folder, plan in iter_condition(campaign, frozen, chunks, gold, result_ids=selected):
        model, limit, arm = key
        for identifier in sorted(selected):
            identity = (*key, identifier)
            if identity in seen or identity not in expected_keys:
                raise ValueError(f"Condição duplicada ou externa: {identity}")
            seen.add(identity)
            refs = {}
            record = current_result(folder / f"{identifier}.json", identifier, plan[identifier], evidence_out=refs)
            if not record or record["status"] != "success":
                raise ValueError(f"Resultado ausente, divergente ou com evidência incompleta: {identity}")
            if "graph" in frozen and arm == "chain-kg" and record.get("kg_snapshot_sha256") != frozen["graph"]["kg_snapshot_sha256"]:
                raise ValueError(f"Identidade do grafo divergente: {identity}")
            if "collection" in frozen and arm != "chain-kg" and record.get("collection_name") != frozen["collection"]:
                raise ValueError(f"Identidade da coleção divergente: {identity}")
            for attempt, relative in refs["attempts"].items():
                if attempts.setdefault(attempt, relative) != relative:
                    raise ValueError("Tentativa associada a mais de um recibo")
            measurements = attributed_usage(campaign, refs)
            row = individual(record, plan[identifier]["condition"], next(iter(record["pipeline_result"]), {}),
                             codes(gold[identifier]), measurements)
            outcomes[arm, row["outcome"], row["reason_empty"] or ""] += 1
            rows_by_method[model, limit, arm].append(row)
            trace = read_json(campaign / refs["trace"])
            for step in trace["steps"]:
                stage = step["step"]
                decision = step.get("decision_audit")
                status = decision["execution_status"] if decision else ("failed" if step["error"] else "completed")
                state[model, arm, stage, status, (decision or {}).get("reason") or ""] += 1
                if decision and decision.get("call_id"):
                    call = decision["call_id"]
                    if call in seen_calls:
                        continue
                    seen_calls.add(call)
                    if decision.get("execution_status") == "completed":
                        counts = diagnostic_indicators(decision, chunks[identifier]["text"])
                        if counts:
                            diag_by_stage[model, arm, stage].update(counts)
                if step.get("elapsed_seconds") is not None:
                    operation_times[model, arm, stage].append(step["elapsed_seconds"])
    if seen != expected_keys or len(seen) != 160:
        raise ValueError("Lote incompleto ou com condições externas")
    receipts = list(receipt_inventory(campaign, frozen["campaign_id"], attempts))
    inventory = []
    for relative, receipt, linked in receipts:
        lane = Path(relative).parent.name
        if not any(lane == f"{family}-{identifier}" for identifier in selected for family in ("chain-kg", "baseline")):
            raise ValueError("Tentativa física externa ao piloto")
        model = Path(relative).parts[0]
        if model not in MODELS:
            raise ValueError("Tentativa física de um modelo externo ao piloto")
        invocation = receipt.get("invocation")
        if not invocation or invocation[0] != receipt["stage"]:
            raise ValueError("Tentativa sem identidade da chamada lógica")
        method, k = invocation[1:3]
        if lane.startswith("baseline-"):
            if method not in METHODS[1:] or k not in LIMITS:
                raise ValueError("Tentativa da baseline sem método ou limite reconhecido")
        elif method is not None or (receipt["stage"] == "DisambiguationResultTop1" and k not in LIMITS):
            raise ValueError("Tentativa CostLink-KG incompatível com a etapa observada")
        inventory.append(dict(model=model, lane=lane, method=method or "chain-kg", k=k,
                              invocation=invocation, attempt_id=receipt["attempt_id"],
                              disposition=receipt.get("physical_send_outcome"), failure=receipt.get("failure"),
                              linked_to_trace=linked, receipt=relative))
    storage = Counter()
    for path in campaign.rglob("*"):
        if path.is_file():
            components = path.relative_to(campaign).parts
            storage[components[1] if components[0] in MODELS else components[0]] += path.stat().st_size
    return {
        "piloto_completo": True, "campaign_id": frozen["campaign_id"], "services": sorted(selected),
        "conditions": len(rows_by_method), "results": len(seen),
        "results_by_method": dict(Counter(key[2] for key in seen)),
        "outcomes": [dict(method=arm, status=outcome, empty_reason=reason or None, n=n)
                     for (arm, outcome, reason), n in sorted(outcomes.items())],
        "states": [dict(model=m, method=a, stage=s, status=status, reason=reason or None, count=n)
                   for (m, a, s, status, reason), n in sorted(state.items())],
        "diagnostics": [dict(model=m, method=a, stage=s, **counts,
                             formal_coverage=counts["formally_valid"] / counts["eligible"])
                        for (m, a, s), counts in sorted(diag_by_stage.items())],
        "attributed_usage": [dict(model=m, k=k, method=a, **consumption(rows))
                             for (m, k, a), rows in sorted(rows_by_method.items())],
        "physical_usage": measure(campaign), "receipts": len(receipts), "attempt_inventory": inventory,
        "operation_seconds": [dict(model=m, method=a, stage=s, n=len(times), total=sum(times), median=median(times))
                              for (m, a, s), times in sorted(operation_times.items())],
        "storage_bytes": dict(storage), "validation_seconds": monotonic() - started,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("definitive_fixture", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    campaign = args.campaign.resolve()
    _, _, records = read_fixture(args.definitive_fixture.resolve())
    freeze_path = campaign / "configuracao-nova.json"
    frozen = read_json(freeze_path)
    if (frozen.get("format") != "costlink-campaign-v1" or not frozen.get("campaign_id")
            or frozen["inputs"] != DEFINITIVE_INPUTS or frozen["definitive_source"] != DEFINITIVE_SOURCE):
        raise ValueError("Identidade da campanha ou dos insumos do piloto divergente")
    chunks = {job["chunk"]["chunk_id"]: job["chunk"] for job in records}
    gold = {job["gold"]["chunk_id"]: job["gold"] for job in records}
    if sorted(chunks) != frozen["corpus"]["service_ids"]:
        raise ValueError("O manifesto não contém o acervo definitivo")
    scope = read_json(campaign / "escopo-atual.json")
    fingerprint = digest_file(freeze_path)
    if (scope.get("campaign_id") != frozen["campaign_id"] or scope.get("controlled_batch") is not True
            or scope.get("planned_results") != 160 or set(scope.get("service_ids", [])) != PILOT_SERVICES
            or scope.get("frozen_sha256") != fingerprint or scope.get("conditions") != 80
            or not 0 < scope["budget_usd"] <= 2 or scope["minimum_credit_usd"] < 1.10):
        raise ValueError("Escopo autorizado do piloto ausente ou divergente")
    report = validate_pilot(campaign, frozen, chunks, gold) | {"freeze_sha256": digest_file(freeze_path)}
    serialized = json.dumps(report, ensure_ascii=False, default=str) + "\n"
    if args.output:
        atomic_bytes(args.output, serialized.encode("utf-8"))
    print(serialized, end="")


if __name__ == "__main__":
    main()
