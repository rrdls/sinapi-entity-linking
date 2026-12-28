"""Aggregate the historical individual CSV and optional comparative recuts without inference."""

from collections import Counter, defaultdict
import csv
import gzip
from itertools import pairwise, product
import json
from pathlib import Path
import sys


def code_set(text):
    return set(text.split("|")) - {""}


def matrix(source):
    with gzip.open(source, "rt", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    by_cell = defaultdict(dict)
    works = set()
    for row in rows:
        cell = by_cell[row["modelo"], row["metodo"], int(row["k"])]
        assert row["id"] not in cell
        cell[row["id"]] = row
        works.add(row["obra"])

    def available(row):
        return bool(code_set(row["padrao_referencia"]) & code_set(row["candidatos_ordenados"]))

    def hit(row):
        return row["desfecho"] == "correct"

    def cell(*keys):
        return by_cell[keys]

    def correct(*keys):
        return sum(map(hit, cell(*keys).values()))

    gains = Counter()
    examples_a = Counter()
    for model, (k, next_k) in product(("gemini", "nano", "qwen", "inkling"), pairwise((5, 10, 15, 20, 25))):
        left, right = cell(model, "chain-kg", k), cell(model, "chain-kg", next_k)
        assert left.keys() == right.keys()
        for service, a in left.items():
            b = right[service]
            old, new = hit(a), hit(b)
            equal = a["candidatos_ordenados"] == b["candidatos_ordenados"]
            if old == new:
                continue
            gains["ganho" if new else "perda"] += 1
            if equal:
                gains["ganho_lista_igual" if new else "perda_lista_igual"] += 1
                gains[f"lista_igual/{model}"] += 1
            if new and not available(a):
                gains["ganho_com_nova_disponibilidade"] += 1
            if model == "gemini" and k == 10:
                examples_a["ganhos" if new else "perdas"] += 1
    final = Counter()
    for model in ("gemini", "nano", "qwen", "inkling"):
        for item in cell(model, "chain-kg", 15).values():
            if hit(item) or not available(item):
                continue
            kind = item["desfecho"]
            final[kind] += 1
            if kind == "empty":
                candidates = code_set(item["candidatos_ordenados"])
                if candidates <= code_set(item["padrao_referencia"]):
                    final["inteiramente_aceitavel"] += 1
                    final["unitaria_aceitavel"] += len(candidates) == 1
    kg, baseline = cell("nano", "chain-kg", 15), cell("nano", "hybrid", 15)
    common = {i for i in kg if available(kg[i]) and available(baseline[i])}
    kg_only = {i for i in common if hit(kg[i]) and not hit(baseline[i])}
    baseline_only = {i for i in common if hit(baseline[i]) and not hit(kg[i])}
    only_gap = {i for i in kg if hit(baseline[i]) and not available(kg[i])}
    report = {
        "n": len(rows), "n_conditions": len(by_cell), "services_per_condition": sorted({len(c) for c in by_cell.values()}),
        "works": len(works), "outcomes": dict(Counter(r["desfecho"] for r in rows)),
        "contrasts_with_higher_hit_for_kg": sum(correct(model, "chain-kg", k) > correct(model, method, k)
            for (model, method, k) in by_cell if method != "chain-kg"),
        "gemini_10_15": dict(examples_a) | {
            "correct_10": correct("gemini", "chain-kg", 10), "correct_15": correct("gemini", "chain-kg", 15),
            "available_10": sum(map(available, cell("gemini", "chain-kg", 10).values())),
            "available_15": sum(map(available, cell("gemini", "chain-kg", 15).values())),
        },
        "transitions_kg": dict(gains),
        "nano_hybrid_common": {"n": len(common), "kg_only": len(kg_only), "hybrid_only": len(baseline_only),
                                "hybrid_only_kg_empty": sum(kg[i]["desfecho"] == "empty" for i in baseline_only),
                                "hybrid_correct_kg_no_option": len(only_gap),
                                "hybrid_correct_kg_first_four": sum(
                                    kg[i]["diagnostico_kg"] in ("classe", "grupo", "caderno", "componente")
                                    for i in only_gap)},
        "unsuccessful_final_decision_kg": dict(final),
        "attributed_calls": sum(int(r["chamadas_atribuidas"]) for r in rows),
    }
    assert report["n"] == 68960 and report["n_conditions"] == 80 and report["services_per_condition"] == [862]
    assert report["outcomes"] == {"correct": 51440, "empty": 12068, "incorrect": 5452}
    assert gains["ganho"] == 319 and gains["perda"] == 215
    return report


def comparisons(source):
    with source.open(encoding="utf-8-sig", newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if "B" in r["recortes"].replace(";", "|").split("|")]
    return {"n": len(rows),
            "body": dict(Counter(r["corpo_integral_json"] for r in rows)),
            "strict": dict(Counter(r["criterio_estrito_publicado_B"] for r in rows)),
            "body_provider_model_equal": sum(
                all(r[x] == "igual" for x in ("corpo_integral_json", "provedor_observado", "modelo_retornado"))
                for r in rows),
            "reported_model_distribution": dict(Counter(r["modelo"] for r in rows))}


if __name__ == "__main__":
    data = matrix(Path(sys.argv[1]))
    if len(sys.argv) == 3:
        data["B"] = comparisons(Path(sys.argv[2]))
    print(json.dumps(data, ensure_ascii=False, indent=2))
