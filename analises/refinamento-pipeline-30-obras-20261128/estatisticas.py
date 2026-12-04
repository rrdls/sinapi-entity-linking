"""Describe paired, clustered errors and observed robustness on the independent evaluation."""
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
import json

import numpy as np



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
