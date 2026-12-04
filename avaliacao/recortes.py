"""Recount the descriptive comparisons in the dissertation from archived outputs."""
from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parent / "analises/refinamento-pipeline-30-obras-20261128/dados-avaliacao-independente"


def main():
    with gzip.open(ARCHIVE / "servicos.json.gz", "rt", encoding="utf-8") as source:
        services = json.load(source)
    by_class = defaultdict(Counter)
    by_ref = defaultdict(Counter)
    lexical = defaultdict(dict)
    with gzip.open(ARCHIVE / "avaliacoes.jsonl.gz", "rt", encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            identifier = row["id"]
            condition = row["model"], row["arm"]
            if row["arm"] == "sparse":
                lexical[row["k"], identifier][row["model"]] = row
            if row["k"] != 15:
                continue
            service = services[identifier]
            correct = bool(set(service["codes"]).intersection(row["selected"]))
            for cells, label in (
                (by_class, service["sinapi_class"]),
                (by_ref, "unica" if len(service["codes"]) == 1 else "multipla"),
            ):
                cells[condition + (label,)].update(total=1, acertos=correct)
    for name, cells in (("resultados-por-classe", by_class), ("resultados-por-referencia", by_ref)):
        with (HERE / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(("modelo", "metodo", "grupo", "servicos", "acertos", "hit_at_1"))
            for (model, method, label), counts in sorted(cells.items()):
                n, hits = counts["total"], counts["acertos"]
                writer.writerow((model, method, label, n, hits, f"{hits / n:.8f}"))
    differences = defaultdict(Counter)
    for (k, identifier), group in lexical.items():
        assert len(group) == 4, identifier
        sequences = {tuple(r["candidates"]) for r in group.values()}
        sets = {frozenset(sequence) for sequence in sequences}
        stat = differences[k]
        stat["listas_identicas" if len(sequences) == 1 else
             "so_ordem" if len(sets) == 1 else "codigos_diferentes"] += 1
        stat["presenca_aceitavel_divergente"] += len({r["first_acceptable_rank"] is not None for r in group.values()}) > 1
    summary = {
        "quantidade_de_codigos_aceitos_por_servico": dict(sorted(Counter(len(s["codes"]) for s in services.values()).items())),
        "divergencias_lexicais_nos_mesmos_servicos": dict(sorted(differences.items())),
    }
    (HERE / "recortes.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
