"""Describe paired, clustered errors and observed robustness on the development works."""
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
from itertools import combinations, product
import json

import numpy as np

from reconciliar import HERE, previous, write_json


def load_rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


def available(row):
    return row["first_acceptable_rank"] is not None


def correct(row):
    return row["outcome"] == "correct"


def divide(a, b):
    return a / b if b else None


def summarize(rows):
    losses = Counter(row["outcome"] for row in rows)
    on_list = sum(available(row) for row in rows)
    n = len(rows)
    hits = losses["correct"]
    return {"n": n, "correct": hits, "unavailable": n - on_list, "available_failed": on_list - hits,
            "outcomes": dict(losses), "hit": divide(hits, n), "candidate_hit": divide(on_list, n),
            "selection_given_available": divide(hits, on_list)}


@lru_cache(maxsize=None)
def project_draws(n):
    return np.random.default_rng(20261128).integers(n, size=(10000, n))


def stability(numerators, denominators, names):
    valid = [i for i, d in enumerate(denominators) if d]
    if not valid:
        return {"projects": 0, "zero_denominator_projects": len(names), "service": None, "work": None}
    num = np.asarray(numerators)[valid]
    den = np.asarray(denominators)[valid]
    names = [names[i] for i in valid]
    draws = project_draws(len(valid))
    project_rates = num / den
    point = (num.sum() / den.sum(), project_rates.mean())
    sims = (num[draws].sum(axis=1) / den[draws].sum(axis=1), project_rates[draws].mean(axis=1))
    ranges = tuple(np.quantile(sim, (.025, .975)) for sim in sims)
    result = {"projects": len(valid), "zero_denominator_projects": len(denominators) - len(valid)}
    for index, label in enumerate(("service", "work")):
        body = {"estimate": float(point[index]), "lo": float(ranges[index][0]), "hi": float(ranges[index][1])}
        if len(valid) > 1:
            omitted = (num.sum() - num) / (den.sum() - den) if index == 0 else (
                project_rates.sum() - project_rates) / (len(valid) - 1)
            at = int(np.argmax(np.abs(omitted - point[index])))
            body.update(leave_one_min=float(omitted.min()), leave_one_max=float(omitted.max()), most_influential=names[at])
        result[label] = body
    return result


def pair(left, right, ids, projects):
    positions = {"both": 0, "neither": 0, "only_pipeline": 0, "only_baseline": 0}
    losses = {"only_pipeline": Counter(), "only_baseline": Counter()}
    work_rows = defaultdict(list)
    common = identical = 0
    on_common = Counter()
    for i in ids:
        a, b = left[i], right[i]
        x, y = correct(a), correct(b)
        key = "both" if x and y else "only_pipeline" if x else "only_baseline" if y else "neither"
        positions[key] += 1
        if x != y:
            loss = b if x else a
            losses[key]["decision" if available(loss) else "retrieval"] += 1
        both_available = available(a) and available(b)
        same_list = a["candidates"] == b["candidates"]
        if both_available:
            common += 1
            on_common["pipeline"] += x
            on_common["baseline"] += y
            if same_list:
                identical += 1
                on_common["pipeline_identical"] += x
                on_common["baseline_identical"] += y
        work_rows[projects[i]].append((int(x) - int(y), int(available(a)) - int(available(b)), both_available, same_list))
    names = sorted(work_rows)
    grouped = [work_rows[p] for p in names]
    return {"n": len(ids), "paired_outcomes": positions, "exclusive_losses": {k: dict(v) for k, v in losses.items()},
            "common_availability": dict(on_common, n=common, identical_ordered_n=identical),
            "hit_difference": stability([sum(r[0] for r in g) for g in grouped], [len(g) for g in grouped], names),
            "candidate_difference": stability([sum(r[1] for r in g) for g in grouped], [len(g) for g in grouped], names),
            "common_decision_difference": stability([sum(r[0] for r in g if r[2]) for g in grouped],
                                                     [sum(r[2] for r in g) for g in grouped], names)}


def origin_difference(table, ids, meta):
    by_work = defaultdict(lambda: defaultdict(list))
    for i in ids:
        by_work[meta[i]["project"]][meta[i]["origin"]].append(table[i])
    keys = sorted(name for name, rows in by_work.items() if all(origin in rows for origin in previous.ORIGINS))
    contrasts = []
    for name in keys:
        mem, qty = [summarize(by_work[name][o]) for o in previous.ORIGINS]
        contrasts.append({"project": name, "memorial_n": mem["n"], "quantitativos_n": qty["n"],
                          "hit_delta": mem["hit"] - qty["hit"], "candidate_delta": mem["candidate_hit"] - qty["candidate_hit"]})
    return {"works_with_both": len(keys), "works": contrasts,
            "mean_work_hit_delta": stability([r["hit_delta"] for r in contrasts], [1] * len(keys), keys),
            "mean_work_candidate_delta": stability([r["candidate_delta"] for r in contrasts], [1] * len(keys), keys)}


def transition(left, right, ids):
    result = Counter()
    for i in ids:
        a, b = left[i], right[i]
        x, y = correct(a), correct(b)
        u, v = available(a), available(b)
        ac, bc = a["candidates"], b["candidates"]
        key = "gained" if y and not x else "lost" if x and not y else "stable_correct" if x else "stable_error"
        result[key] += 1
        result["availability_gained"] += v and not u
        result["availability_lost"] += u and not v
        result["discarded_candidates"] += bool(set(ac) - set(bc))
        result["identical_list"] += ac == bc
        if x != y:
            result[f"{key}_with_both_available"] += u and v
            result[f"{key}_with_identical_list"] += ac == bc
    return dict(result)


def rank_band(r):
    if r is None:
        return "ausente"
    return "1" if r == 1 else "2–5" if r <= 5 else "6–10" if r <= 10 else "11–15" if r <= 15 else "16–25"


def compute():
    meta = previous.read(HERE / "servicos.json")
    tables = defaultdict(dict)
    all_rows = load_rows(HERE / "avaliacoes.jsonl.gz")
    for row in all_rows:
        key = row["model"], row["k"], row["arm"]
        assert row["id"] not in tables[key]
        tables[key][row["id"]] = row
    ids = sorted(meta)
    projects = {i: meta[i]["project"] for i in ids}
    assert len(tables) == 80 and all(set(table) == set(meta) for table in tables.values())
    work_ids = sorted(set(projects.values()))
    origin = {label: [i for i in ids if meta[i]["origin"] == label] for label in previous.ORIGINS}
    origin["sem_pendencias_gold"] = [i for i in ids if not meta[i]["gold_pending"]]
    len_limits = np.quantile([meta[i]["word_count"] for i in ids], (.25, .5, .75), method="higher").tolist()
    strata = defaultdict(lambda: defaultdict(list))
    for i in ids:
        r = meta[i]
        for dim in ("project", "region", "class", "origin"):
            strata[dim][r[dim]].append(i)
        strata["origin_class"][f'{r["origin"]}/{r["class"]}'].append(i)
        strata["length_quartile"][str(int(np.searchsorted(len_limits, r["word_count"], side="left")) + 1)].append(i)
        strata["accepted_alternatives"]["1" if len(r["gold_codes"]) == 1 else "2–3" if len(r["gold_codes"]) <= 3 else "4+"].append(i)
    aggregates = {}
    pairs = {}
    origin_contrast = {}
    ks = {}
    recurrence = {}
    overlaps = {}
    for (model, k, arm), table in sorted(tables.items()):
        key = f"{model}/{k}/{arm}"
        rowset = list(table.values())
        totals = summarize(rowset)
        assert totals["n"] == sum(totals["outcomes"].values())
        assert totals["n"] - totals["correct"] == totals["unavailable"] + totals["available_failed"]
        dims = {dim: {name: dict(summarize([table[i] for i in keys]), n_projects=len({projects[i] for i in keys}))
                      for name, keys in parts.items()} for dim, parts in strata.items()}
        rank_groups = defaultdict(list)
        for r in rowset:
            rank_groups[rank_band(r["first_acceptable_rank"])].append(r)
        grouped = [[table[i] for i in strata["project"][p]] for p in work_ids]
        constant_den = [len(rows) for rows in grouped]
        errors = [sum(not correct(r) for r in rows) for rows in grouped]
        on_list = [sum(available(r) for r in rows) for rows in grouped]
        error_decision = [sum(available(r) and not correct(r) for r in rows) for rows in grouped]
        aggregates[key] = {
            "total": totals, "strata": dims,
            "without_pending_gold": summarize([table[i] for i in origin["sem_pendencias_gold"]]),
            "rank_band": {band: summarize(rows) for band, rows in rank_groups.items()},
            "error_stability": stability(errors, constant_den, work_ids),
            "decision_error_given_available_stability": stability(error_decision, on_list, work_ids),
            "most_errors_top3_share": divide(sum(sorted(errors, reverse=True)[:3]), sum(errors)),
        }
        origin_contrast[key] = origin_difference(table, ids, meta)
        if arm != "chain-kg":
            pipeline = tables[model, k, "chain-kg"]
            pairs[key] = {scope: pair(pipeline, table, keys, projects) for scope, keys in {"total": ids, **origin}.items()}
        if k != previous.KS[-1]:
            next_k = previous.KS[previous.KS.index(k) + 1]
            ks[f"{model}/{arm}/{k}->{next_k}"] = transition(table, tables[model, next_k, arm], ids)
    for model, arm in product(previous.MODELS, previous.ARMS):
        by_k = [tables[model, k, arm] for k in previous.KS]
        err_count = {i: sum(not correct(table[i]) for table in by_k) for i in ids}
        recurrence[f"{model}/{arm}"] = {
            "error_k_count_distribution": dict(Counter(err_count.values())),
            "errors_at_every_k": [i for i, n in err_count.items() if n == len(by_k)],
            "correct_at_every_k": sum(v == 0 for v in err_count.values()),
        }
    for k, arm in product(previous.KS, previous.ARMS):
        per_model = {model: {i for i in ids if not correct(tables[model, k, arm][i])} for model in previous.MODELS}
        overlaps[f"{k}/{arm}"] = {
            "failed_all_models": sorted(set.intersection(*per_model.values())),
            "failed_one_or_more_models": len(set.union(*per_model.values())),
            "pairwise": {f"{a}/{b}": {"intersection": len(per_model[a] & per_model[b]),
                                      "union": len(per_model[a] | per_model[b])}
                         for a, b in combinations(previous.MODELS, 2)},
        }
    write_json(HERE / "estatisticas.json", {"method": {"seed": 20261128, "draws": 10000, "resampling_unit": "obra",
                                                    "quartile_upper_word_count": len_limits},
                                          "conditions": aggregates, "paired_comparisons": pairs, "origin_within_works": origin_contrast,
                                          "adjacent_k_transitions": ks, "recurrence": recurrence, "between_models": overlaps})
    print(len(aggregates), len(pairs), len(origin_contrast), len(ks), len(recurrence), len(overlaps))


if __name__ == "__main__":
    compute()
