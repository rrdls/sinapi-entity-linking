"""Audit acceptable catalogue routes, attributes and candidate losses for the Pipeline KG."""
from collections import Counter, defaultdict
import gzip
from itertools import product
import json

from estatisticas import load_rows, stability
from reconciliar import HERE, digest, previous, relative, write_json, write_rows

ROUTES = ("classe", "grupo", "caderno", "componente")
CONFLICT = "conflito de atributos observado"
EARLY_RETRIEVAL = "recuperação anterior ao pool global"
GLOBAL_CUT = "corte global"
DECISION = "decisão final"
NO_ROUTE = "sem caminho no catálogo"


def strings(mapping, fields):
    return tuple(mapping.get(field) for field in fields)


def branch_signature(branch):
    return strings(branch, ("grupo_funcional_id", "caderno", "normalized_component"))


def inspect_routes(item, paths, acceptable, available, correct):
    classes = {entry["codigo"] for entry in (item.get("sinapi_classification") or {}).get("classes", [])}
    groups = {strings(g, ("classe", "grupo_funcional_id"))
              for g in (item.get("functional_group_classification") or {}).get("groups", [])}
    books = {strings(b, ("classe", "grupo_funcional_id", "caderno"))
             for b in (item.get("caderno_classification") or {}).get("items", [])}
    branches = item.get("component_branches") or []
    by_branch = defaultdict(list)
    for b in branches:
        by_branch[branch_signature(b)].append(b)
    filters = (classes, groups, books, by_branch)
    route_sizes = [len(paths)]
    first = None
    for label, indices, selected in zip(ROUTES, ((1, 2), (1, 3), (1, 4), (2, 5)), filters):
        start, stop = indices
        if paths:
            if label == "classe":
                paths = {r for r in paths if r[1] in selected}
            else:
                paths = {r for r in paths if r[start:stop] in selected}
            if not paths:
                first = label
        route_sizes.append(len(paths))
    viable_branches = {r[2:] for r in paths}
    route_codes = {r[0] for r in paths}
    disclosed = []
    local_gold = set()
    exclusion_codes = set()
    visible = set()
    for signature in sorted(viable_branches, key=str):
        signature_codes = {r[0] for r in paths if r[2:] == signature}
        for branch in by_branch[signature]:
            local = [str(c["codigo_sinapi"]) for c in branch["candidates"]]
            visible.update(local)
            local_gold.update(signature_codes.intersection(local))
            for excluded in branch.get("excluded_attribute_conflicts", []):
                if str(excluded["code"]) in signature_codes:
                    exclusion_codes.add(str(excluded["code"]))
                    disclosed.append({"branch": signature, **excluded})
    assert local_gold <= acceptable and exclusion_codes <= acceptable
    if correct:
        observed = "acerto"
    elif available:
        observed = DECISION
    elif not route_sizes[0]:
        observed = NO_ROUTE
    elif first:
        observed = first
    elif local_gold:
        observed = GLOBAL_CUT
    elif disclosed:
        observed = CONFLICT
    else:
        observed = EARLY_RETRIEVAL
    chosen_components = (item.get("component_resolution") or {}).get("selected") or []
    return {"loss": observed, "route_sizes": route_sizes, "first_route_loss": first,
            "classes": sorted(classes), "groups": sorted(groups), "books": sorted(books),
            "branch_count": len(branches), "colliding_branch_count": len(branches) - len(by_branch),
            "selected_component_count": len(chosen_components),
            "viable_branch_count": sum(len(by_branch[b]) for b in viable_branches),
            "route_codes": sorted(route_codes), "acceptable_in_viable_local_lists": sorted(local_gold),
            "total_candidate_union_on_viable_branches": len(visible), "exclusions": disclosed,
            "all_viable_reference_codes_with_logged_conflict": bool(route_codes and route_codes <= exclusion_codes)}


def attribute_mismatches(per_attr):
    for key, facts in sorted((per_attr or {}).items()):
        gold = sum(v["count"] for v in facts["gold_counts"])
        pred = sum(v["count"] for v in facts["pred_counts"])
        matched = sum(v["count"] for v in facts["matched_counts"])
        assert 0 <= matched <= min(gold, pred)
        yield key, (gold, pred, matched)


def classify_stage(name, row):
    reference = row["route_sizes"]
    idx = ROUTES.index(name)
    opportunity = bool(reference[idx])
    lost = opportunity and not reference[idx + 1]
    selected = {"classe": row["classes"], "grupo": row["groups"], "caderno": row["books"],
                "componente": row["branch_count"]}[name]
    return opportunity, lost, lost and not selected


def stage_summary(rows, meta):
    by_model = Counter(r["loss"] for r in rows)
    assert sum(by_model.values()) == len(rows)
    stats = {}
    for name in ROUTES:
        by_work = defaultdict(Counter)
        for row in rows:
            opportunity, lost, empty = classify_stage(name, row)
            c = by_work[meta[row["id"]]["project"]]
            c.update({"opportunities": int(opportunity), "lost": int(lost), "empty": int(empty),
                      "lost_but_final_correct": int(lost and row["loss"] == "acerto")})
        accumulated = sum(by_work.values(), Counter())
        works = sorted(by_work)
        stats[name] = dict(accumulated, conditional_loss_stability=stability(
            [by_work[p]["lost"] for p in works], [by_work[p]["opportunities"] for p in works], works))
    cc = defaultdict(Counter)
    stage_details = defaultdict(Counter)
    for row in rows:
        if row["first_route_loss"] == "classe":
            cc[meta[row["id"]]["class"]].update(row["classes"] or ["∅"])
        for stage, dimension in (("grupo", "groups"), ("caderno", "books")):
            if row["first_route_loss"] != stage:
                continue
            members = ["/".join(v) for v in row[dimension]]
            stage_details[stage].update(members or ["∅"])
    attrs = defaultdict(Counter)
    conflict_keys = Counter()
    missing_basis = 0
    for row in rows:
        if row["attribute_basis"] is None:
            missing_basis += 1
        stratum = "acerto" if row["loss"] == "acerto" else "erro"
        for key, (gold, pred, matched) in row["attribute_counts"].items():
            attrs[f"{stratum}/{key}"].update({"gold": gold, "predicted": pred, "matched": matched,
                                             "cardinality_deficit": max(gold - pred, 0),
                                             "cardinality_surplus": max(pred - gold, 0),
                                             "unmatched_gold": gold - matched, "unmatched_predictions": pred - matched,
                                             "services_observed": 1})
        if row["loss"] == CONFLICT:
            conflict_keys.update({attr for exclusion in row["exclusions"] for attr in exclusion["conflicts"]})
    return {"first_loss": dict(by_model), "structural_funnel": stats,
            "class_confusions": dict(cc), "group_and_book_predictions_at_loss": dict(stage_details),
            "attribute_basis_missing": missing_basis, "attribute_counts": dict(attrs),
            "conflict_services_per_attribute": dict(sorted(conflict_keys.items())),
            "all_viable_codes_with_conflict_of_errors_marked_conflict": sum(
                r["loss"] == CONFLICT and r["all_viable_reference_codes_with_logged_conflict"] for r in rows),
            "multi_branch_collision_instances": sum(r["colliding_branch_count"] for r in rows),
            "lost_route_with_reference_in_global": sum(bool(r["first_route_loss"] and r["reference_rank"]) for r in rows),
            "legacy_loss_disagreement": sum(r["loss"] != r.get("previous_loss", r["loss"]) for r in rows)}


def compute():
    catalog = HERE.parent / "fechamento-dissertacao-20261127" / "erros" / "caminhos-catalogo.json"
    frozen = previous.read(HERE / "reconciliacao.json")
    reference_path = previous.locations("gemini", "chain-kg", 15)[2] / "manifest.json"
    reference = previous.read(reference_path)
    assert reference["graphdb"]["kg_snapshot_sha256"] == frozen["catalogue_sha256"]
    if not catalog.is_file():
        routes = previous.graph_routes(reference)
        mapping = {code: sorted(values) for code, values in sorted(routes.items())}
        catalog = HERE / "caminhos-catalogo-local.json"
        write_json(catalog, mapping)
    data = catalog.read_bytes()
    historic = HERE.parent / "fechamento-dissertacao-20261127" / "erros" / "diagnostico-completo.json.gz"
    previous_catalogue_sha = json.loads(gzip.decompress(historic.read_bytes()))["artifacts"]["caminhos-catalogo.json"]
    assert digest(data) == previous_catalogue_sha
    routes = {code: {tuple(r) for r in rs} for code, rs in previous.read(catalog).items()}
    meta = previous.read(HERE / "servicos.json")
    assessments = {(r["model"], r["k"], r["id"]): r for r in load_rows(HERE / "avaliacoes.jsonl.gz") if r["arm"] == "chain-kg"}
    intermediate = {(r["model"], r["k"], r["id"]): r for r in load_rows(HERE / "metricas-intermediarias.jsonl.gz")}
    assert assessments.keys() == intermediate.keys()
    all_rows, summaries = [], {}
    raw_groups = {}
    for model, k in product(previous.MODELS, previous.KS):
        directory, _, _ = previous.locations(model, "chain-kg", k)
        manifest = previous.read(directory / "manifest.json")
        rows = []
        for identifier in sorted(meta):
            location = directory / f"{identifier}.json"
            raw_bytes = location.read_bytes()
            raw = previous.current_result(location, identifier, manifest["inputs"][identifier])
            assert raw["status"] == "success"
            item, = raw["pipeline_result"]
            key = model, k, identifier
            rec, metrics = assessments[key], intermediate[key]
            acceptable = set(meta[identifier]["gold_codes"])
            gold, = raw["gold_items"]
            assert acceptable == {str(x["code"]) for x in gold["gold_disambiguation"]}
            reach = set().union(*(routes.get(code, set()) for code in acceptable))
            dossier = inspect_routes(item, reach, acceptable, rec["first_acceptable_rank"] is not None, rec["outcome"] == "correct")
            summary = dict(model=model, k=k, id=identifier, **dossier, outcome=rec["outcome"],
                           previous_loss=rec["previous_loss"] or "acerto", reference_rank=rec["first_acceptable_rank"],
                           attribute_basis=metrics["attribute_basis"],
                           attribute_counts=dict(attribute_mismatches(metrics["attribute_scores"])),
                           native_stage_hits={s: metrics[s] for s in previous.STAGES},
                           raw_path=relative(location), raw_sha256=digest(raw_bytes),
                           trace_sha256=(raw.get("trace") or {}).get("sha256"))
            rows.append(summary)
        summaries[f"{model}/{k}"] = stage_summary(rows, meta)
        raw_groups[f"{model}/{k}"] = digest("".join(r["id"]+":"+r["raw_sha256"]+"\n" for r in rows).encode())
        all_rows.extend(rows)
    assert len(all_rows) == 15080
    write_rows(HERE / "caminhos-por-servico.jsonl.gz", all_rows)
    discrepancies = [r for r in all_rows if r["loss"] != r["previous_loss"]]
    write_json(HERE / "diagnostico-etapas.json", {"n": len(all_rows), "catalogue_sha256": previous_catalogue_sha,
                                                  "raw_hash_ledgers": raw_groups, "conditions": summaries,
                                                  "legacy_disagreements": [
                                                      {k: r[k] for k in ("model", "k", "id", "loss", "previous_loss")}
                                                      for r in discrepancies]})
    print(len(all_rows), len(discrepancies), sum(r["colliding_branch_count"] for r in all_rows))


if __name__ == "__main__":
    compute()
