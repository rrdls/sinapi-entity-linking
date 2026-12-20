"""Verify and analyse the completed independent campaign without inference."""
import argparse
from collections import Counter, defaultdict
from itertools import pairwise, product
import json
import math
from pathlib import Path
from unicodedata import normalize

from evaluation_kg.benchmark_artifacts import current_result, digest_file

from etapas import ROUTES, classify_stage, inspect_routes
from estatisticas import correct, origin_difference, pair, summarize, transition
from reconciliar import HERE, previous, write_json, write_rows
from recursos import distribution


REGISTER = HERE / "REGISTRO-AVALIACAO-INDEPENDENTE.json"
CAMPAIGN = previous.ROOT / "dados-locais/campanha-independente-30-obras/revisada"


def read(path):
    return json.loads(path.read_bytes())


def checked(artifact):
    path = previous.ROOT / artifact["caminho"]
    if digest_file(path) != artifact["sha256"]:
        raise ValueError(f"SHA-256 divergente: {path}")
    return path


def load_services(register):
    services = {}
    for project, work in register["acervo"]["obras"].items():
        for origin, group in work["origens"].items():
            golds = read(checked(group["gold"]))
            assert len(golds) == group["n"] and len({g["chunk_id"] for g in golds}) == len(golds)
            assert {g["chunk_id"] for g in golds} == set(group["ids"])
            for gold in golds:
                identifier = gold["chunk_id"]
                item, = gold["gold_items"]
                codes = {str(c["code"]) for c in item["gold_disambiguation"]}
                assert codes and identifier not in services
                services[identifier] = dict(
                    project=project, origin=origin, region=work["regiao"], work_type=work["tipo"],
                    sinapi_class=item["gold_classification"]["classe_sinapi"],
                    codes=sorted(codes), gold_items=gold["gold_items"],
                )
    totals = register["acervo"]["totais"]
    assert len(services) == totals["total"]
    assert Counter(s["origin"] for s in services.values()) == {k: v for k, v in totals.items() if k != "total"}
    return services


def normalized_text(text):
    return " ".join(normalize("NFKC", text).casefold().split())


def marked_target(chunk):
    text = chunk["text"].strip()
    prefix = "Serviço-alvo: "
    if text.startswith(prefix):
        return normalized_text(text[len(prefix):].split("\nContexto documental:\n", 1)[0])
    return None


def audit_corpus_separation(register):
    reference = read(HERE / "reconciliacao.json")
    development_sha256 = digest_file(previous.SOURCE)
    assert development_sha256 == reference["input_sha256"]
    development = [(r["project"], r["chunk"]) for r in read(previous.SOURCE)["rows"]]
    evaluation = [
        (project, json.loads(line))
        for project, work in register["acervo"]["obras"].items()
        for group in work["origens"].values()
        for line in checked(group["entradas"]).read_bytes().splitlines()
        if line.strip()
    ]
    assert len(development) == reference["n_services"]
    assert len(evaluation) == register["acervo"]["totais"]["total"]
    checks = {
        "project_ids": lambda project, chunk: project,
        "service_ids": lambda project, chunk: chunk["chunk_id"],
        "document_hashes": lambda project, chunk: chunk.get("source_pdf_sha256"),
        "normalized_full_texts": lambda project, chunk: normalized_text(chunk["text"]),
        "normalized_marked_targets": lambda project, chunk: marked_target(chunk),
    }
    overlap = {}
    for field, value in checks.items():
        original = {value(p, c) for p, c in development} - {None, ""}
        held_out = Counter(value(p, c) for p, c in evaluation)
        held_out.pop(None, None)
        held_out.pop("", None)
        shared = original.intersection(held_out)
        overlap[field] = dict(
            unique_development=len(original), unique_evaluation=len(held_out),
            unique_shared=len(shared), evaluation_services_with_shared_value=sum(held_out[x] for x in shared),
            evaluation_services_with_value=sum(held_out.values()),
        )
    for field in ("project_ids", "service_ids", "document_hashes"):
        assert not overlap[field]["unique_shared"], field
    return dict(development_input_sha256=development_sha256, comparisons=overlap)


def condition(model, arm, k, services, register_sha, model_settings, routes, campaign):
    holder = campaign / model / ("chain-kg" if arm == "chain-kg" else "baseline") / "results"
    folder, = holder.glob(f"*-{arm}-k{k}")
    manifest, report = (read(folder / name) for name in ("manifest.json", "report.json"))
    settings = manifest["settings"]
    assert settings["registro_sha256"] == register_sha and settings["modelo"] == model_settings
    assert settings["arm"] == arm and settings["candidate_k"] == k and manifest["final_top_k"] == 1
    assert manifest["inputs"].keys() == services.keys()
    assert report["planned_queries"] == report["successful_queries"] == len(services)
    assert report["missing_queries"] == report["execution_errors"] == 0
    native = {row["query_id"]: row for row in report["per_query"]}
    decisions = {row["query_id"]: row for row in report["service_decisions"]["per_service"]}
    assert native.keys() == decisions.keys() == services.keys()
    assert len(native) == len(report["per_query"]) == len(report["service_decisions"]["per_service"])
    rows, diagnostic = {}, []
    for identifier, service in services.items():
        path = folder / f"{identifier}.json"
        entry = manifest["inputs"][identifier]
        result = current_result(path, identifier, entry)
        assert result and result["status"] == "success", (model, arm, k, identifier)
        assert entry["gold_items"] == service["gold_items"]
        assert result["input_origin"] == entry["input_origin"] == service["origin"]
        assert result["source_project"] == service["project"]
        metric = native[identifier]
        selected = [str(c) for c in metric["final_code_quality"]["returned_codes"]]
        candidates = [str(c) for c in metric["candidate_recall"]["candidate_codes"]]
        acceptable = set(service["codes"])
        rank = next((i for i, code in enumerate(candidates, 1) if code in acceptable), None)
        outcome = decisions[identifier]["outcome"]
        correct = outcome == "correct"
        assert correct == bool(acceptable.intersection(selected)) == bool(metric["disambiguation"]["hits_at_1"])
        assert (rank is not None) == bool(metric["candidate_recall"]["hits"])
        assert len(selected) <= 1 and (not correct or rank is not None)
        usage = result.get("token_usage") or {}
        rows[identifier] = dict(
            model=model, k=k, arm=arm, id=identifier, outcome=outcome, selected=selected,
            candidates=candidates, first_acceptable_rank=rank, elapsed_seconds=result.get("elapsed_seconds"),
            tokens=(usage.get("totals") or {}).get("total_tokens"), calls=usage.get("call_count"),
        )
        if arm == "chain-kg":
            item, = result["pipeline_result"]
            viable = set().union(*(routes.get(code, set()) for code in acceptable))
            diag = inspect_routes(item, viable, acceptable, rank is not None, correct)
            diagnostic.append(dict(
                model=model, k=k, id=identifier, outcome=outcome, **diag,
                intermediate={name: metric.get(name) for name in previous.STAGES},
                attributes=metric.get("extraction"), raw_path=str(path),
                trace_sha256=(result.get("trace") or {}).get("sha256"),
            ))
    assert sum(row["outcome"] == "correct" for row in rows.values()) == report["service_decisions"]["summary"]["correct"]
    return rows, diagnostic


def breakdown(rows, services):
    result = {"total": summarize(rows.values())}
    for field in ("project", "origin", "sinapi_class", "region", "work_type"):
        groups = defaultdict(list)
        for identifier, row in rows.items():
            groups[services[identifier][field]].append(row)
        result[field] = {key: summarize(group) for key, group in groups.items()}
    result["mean_hit_by_work"] = sum(p["hit"] for p in result["project"].values()) / len(result["project"])
    result["origin_contrast_within_work"] = origin_difference(rows, list(rows), services)
    result["resources"] = {key: distribution([r[key] for r in rows.values() if isinstance(r[key], (int, float))])
                           for key in ("elapsed_seconds", "tokens", "calls")}
    return result


def loss_breakdown(diagnostics, services):
    counts = defaultdict(Counter)
    for row in diagnostics:
        service = services[row["id"]]
        counts["total"][row["loss"]] += 1
        for field in ("origin", "sinapi_class", "project"):
            counts[f"{field}/{service[field]}"][row["loss"]] += 1
    return {group: dict(c) for group, c in counts.items()}


def route_funnel(diagnostics):
    counts = {}
    for stage in ROUTES:
        stage_counts = Counter()
        for row in diagnostics:
            opportunity, lost, empty = classify_stage(stage, row)
            stage_counts["opportunities"] += opportunity
            stage_counts["lost"] += lost
            stage_counts["lost_with_empty_selection"] += empty
        counts[stage] = dict(stage_counts)
    return counts


def limit_sensitivity(indexes, models, arms, limits, services):
    transitions, recurring = {}, {}
    for model, arm in product(models, arms):
        prefix = f"{model}/{arm}"
        tables = {k: indexes[f"{model}/{k}/{arm}"] for k in limits}
        for lower, upper in pairwise(limits):
            transitions[f"{prefix}/{lower}->{upper}"] = transition(tables[lower], tables[upper], services)
        recurring[prefix] = [
            identifier for identifier in services
            if all(not correct(table[identifier]) for table in tables.values())
        ]
    common = {}
    for k, arm in product(limits, arms):
        common[f"{k}/{arm}"] = [
            identifier for identifier in services
            if all(not correct(indexes[f"{model}/{k}/{arm}"][identifier]) for model in models)
        ]
    return dict(adjacent_transitions=transitions, failed_at_all_limits=recurring, failed_with_all_models=common)


def transport_totals(campaign, model):
    """Count HTTP attempts and replay events once across candidate limits."""
    totals = {}
    for family in ("chain-kg", "baseline"):
        counts, statuses, finishes, errors = Counter(), Counter(), Counter(), Counter()
        charges, confirmed, reserved = [], [], []
        times = []
        for folder in (campaign / model / "http").glob(f"{family}-*"):
            reuses = folder / "reuses.jsonl"
            if reuses.is_file():
                counts["reuse_events"] += sum(1 for line in reuses.read_bytes().splitlines() if line)
            for path in folder.glob("*-receipt.json"):
                row = read(path)
                counts["receipts"] += 1
                statuses[str(row.get("http"))] += 1
                finishes.update(str(reason) for reason in row["finish"])
                if row.get("transport_error"):
                    errors[row["transport_error"]] += 1
                times.append(row["elapsed_seconds"])
                charges.append(row["charged_usd"])
                usage = row.get("usage") or {}
                if isinstance(usage.get("cost"), (int, float)):
                    confirmed.append(usage["cost"])
                if isinstance(usage.get("total_tokens"), int):
                    counts["requests_with_reported_tokens"] += 1
                    for name in ("prompt_tokens", "completion_tokens", "total_tokens"):
                        counts[name] += usage.get(name) or 0
                    counts["reasoning_tokens"] += (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
            for path in folder.glob("*-reservation.json"):
                receipt = path.with_name(path.name.replace("-reservation.json", "-receipt.json"))
                if not receipt.is_file():
                    reserved.append(read(path)["bound"])
        totals[family] = dict(
            counts, http_statuses=dict(statuses), finish_reasons=dict(finishes), transport_errors=dict(errors),
            cost_confirmed_usd=math.fsum(confirmed), costs_with_confirmation=len(confirmed),
            cost_accounted_usd=math.fsum(charges + reserved),
            receipts_without_cost=len(charges) - len(confirmed), reservations_without_receipt=len(reserved),
            latency_seconds=distribution(times),
        )
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign", type=Path, default=CAMPAIGN)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    state = read(args.campaign / "estado.json")
    if state["completa"] is not True:
        parser.error("A campanha deve estar completa antes da apuração final.")
    register = read(REGISTER)
    settings, sha = register["configuracao"], digest_file(REGISTER)
    services = load_services(register)
    separation = audit_corpus_separation(register)
    routes = previous.graph_routes({"classes": settings["classes"], "graphdb": register["catalogo_e_indice"]["graphdb"]})
    projects = {ident: data["project"] for ident, data in services.items()}
    indexes, diagnostics, summary, contrasts = {}, [], {}, {}
    for model, k, arm in product(settings["modelos"], settings["k"], settings["metodos"]):
        key = f"{model}/{k}/{arm}"
        rows, detail = condition(model, arm, k, services, sha, settings["modelos"][model], routes, args.campaign)
        indexes[key] = rows
        diagnostics.extend(detail)
        summary[key] = breakdown(rows, services)
        if detail:
            summary[key]["first_observable_loss"] = loss_breakdown(detail, services)
            summary[key]["route_funnel"] = route_funnel(detail)
        if arm != "chain-kg":
            contrasts[key] = pair(indexes[f"{model}/{k}/chain-kg"], rows, list(services), projects)
    assert len(indexes) == settings["condicoes"]
    assert sum(map(len, indexes.values())) == settings["registros_planejados"]
    transport = {model: transport_totals(args.campaign, model) for model in settings["modelos"]}
    accounted = math.fsum(bucket["cost_accounted_usd"] for families in transport.values() for bucket in families.values())
    assert math.isclose(accounted, state["custo_contabilizado_usd"], abs_tol=1e-6)
    args.output.mkdir(parents=True, exist_ok=True)
    sensitivity = limit_sensitivity(indexes, settings["modelos"], settings["metodos"], settings["k"], services)
    write_json(args.output / "estatisticas.json",
               dict(registro_sha256=sha, corpus_separation=separation, conditions=summary,
                    contrasts=contrasts, transport=transport, limit_sensitivity=sensitivity))
    write_json(args.output / "servicos.json", services)
    write_rows(args.output / "avaliacoes.jsonl.gz", (r for rows in indexes.values() for r in rows.values()))
    write_rows(args.output / "caminhos-por-servico.jsonl.gz", diagnostics)


if __name__ == "__main__":
    main()
