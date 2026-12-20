"""Recompute paired stability and full condition tables from tracked campaign lots."""
from collections import Counter
import csv
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MODELS = ("gemini", "nano", "qwen", "inkling")
ARMS = ("chain-kg", "hybrid", "dense", "sparse")
KS = (5, 10, 15, 20, 25)
OUTCOMES = ("correct", "candidate")
SUBSETS = ("total", "memorial", "quantitativos", "gold_sem_pendencias")
DRAWS = 10_000
SEED = 20261127
MODEL_NAMES = dict(zip(MODELS, ("Gemini 3.1 Flash-Lite", "GPT-5.4 nano", "Qwen 3.8 Flash", "Inkling 2 Mini")))
METHOD_NAMES = dict(zip(ARMS, ("Pipeline KG", "Híbrida", "Semântica", "Lexical")))


def load(path):
    return json.loads(path.read_bytes())


def campaign(model, sources):
    folder = (HERE.parent / "campanha-gemini-20261126" if model == "gemini"
              else HERE.parent / "campanha-modelos-20261126" / model)
    result = {}
    for path in sorted((folder / "lotes").glob("*.json")):
        sources[str(path.relative_to(HERE.parent))] = sha256(path.read_bytes()).hexdigest()
        for row in load(path)["rows"]:
            identifier = row["id"]
            if identifier in result:
                raise ValueError(f"Registro repetido: {model}/{identifier}")
            result[identifier] = row
    path = folder / "resumo.json"
    sources[str(path.relative_to(HERE.parent))] = sha256(path.read_bytes()).hexdigest()
    return result, load(path)


def bootstrap(counts, differences, sampled):
    """Both methods are evaluated on the same works in each draw."""
    rates = differences / counts
    out = {}
    for estimand, point, simulations, omit_one in (
        ("servico", differences.sum() / counts.sum(),
         differences[sampled].sum(axis=1) / counts[sampled].sum(axis=1),
         (differences.sum() - differences) / (counts.sum() - counts)),
        ("obra", rates.mean(), rates[sampled].mean(axis=1),
         (rates.sum() - rates) / (len(rates) - 1)),
    ):
        limits = np.percentile(simulations, (2.5, 97.5), method="linear")
        influence = int(np.argmax(np.abs(omit_one - point)))
        out[estimand] = dict(delta=float(point * 100),
                             lo=float(limits[0] * 100), hi=float(limits[1] * 100),
                             omit_min=float(omit_one.min() * 100),
                             omit_max=float(omit_one.max() * 100),
                             influence_index=influence)
    return out


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def compute():
    frozen = load(HERE / "dados-consolidados.json")
    sources = {}
    conditions, contrasts, by_project = [], [], []
    metadata = None
    subsets = {}
    for model in MODELS:
        rows, summary = campaign(model, sources)
        keys = sorted(rows)
        meta = [(key, rows[key]["project"], rows[key]["origin"], rows[key]["region"]) for key in keys]
        assert len(keys) == 754 and len({m[1] for m in meta}) == 30
        if metadata is None:
            metadata = meta
            pending = set(summary["unresolved_gold"])
            assert len(pending) == 9
            rng = np.random.Generator(np.random.PCG64(SEED))
            for scope in SUBSETS:
                selected = [key for key, _, origin, _ in meta
                            if scope == "total" or scope == origin or
                            (scope == "gold_sem_pendencias" and key not in pending)]
                projects = sorted({rows[key]["project"] for key in selected})
                grouped = [[key for key in selected if rows[key]["project"] == project] for project in projects]
                sampled = rng.integers(len(projects), size=(DRAWS, len(projects)))
                subsets[scope] = (selected, projects, grouped, sampled)
        assert metadata == meta and pending == set(summary["unresolved_gold"])

        for k in KS:
            observations = {arm: {key: rows[key]["arms"][arm][str(k)] for key in keys} for arm in ARMS}
            for scope, (selected, projects, grouped, sampled) in subsets.items():
                counts = np.asarray([len(ids) for ids in grouped])
                aggregates = {}
                for arm in ARMS:
                    obs = observations[arm]
                    assert all(obs[i]["status"] == "success" and len(obs[i]["selected"]) <= 1
                               and (not obs[i]["correct"] or obs[i]["any_gold_in_candidates"]) for i in selected)
                    hits = np.asarray([sum(bool(obs[i]["correct"]) for i in ids) for ids in grouped])
                    avail = np.asarray([sum(bool(obs[i]["any_gold_in_candidates"]) for i in ids) for ids in grouped])
                    no_code = np.asarray([sum(not obs[i]["selected"] for i in ids) for ids in grouped])
                    aggregates[arm] = {"correct": hits, "candidate": avail}
                    total = len(selected)
                    correct, available, without_code = [int(v.sum()) for v in (hits, avail, no_code)]
                    original = frozen["conditions"][f"{model}/{k}/{arm}"][scope]
                    states = original["counts"]
                    blank, invalid = states.get("empty", 0), states.get("invalid_output", 0)
                    assert (total, correct, available, without_code) == (
                        original["n"], states.get("correct", 0), original["candidate_hits"], blank + invalid), (
                        model, k, arm, scope, (total, correct, available, without_code), original)
                    assert total - correct - without_code == states.get("incorrect", 0)
                    usage = summary["arms"][arm][str(k)]["native_summary"]["token_usage"]
                    conditions.append(dict(model=model, k=k, method=arm, subset=scope, n=total,
                                           projects=len(projects), hit=correct, available=available,
                                           wrong=total-correct-without_code, empty=blank, invalid=invalid,
                                           no_acceptable=total-available, available_miss=available-correct,
                                           calls_mean=usage["llm_calls"]["mean"] if scope=="total" else "",
                                           tokens_mean=usage["total_tokens"]["mean"] if scope=="total" else "",
                                           tokens_sd=usage["total_tokens"]["std"] if scope=="total" else "",
                                           token_n=usage["queries_with_token_data"] if scope=="total" else ""))
                    for j, project in enumerate(projects):
                        by_project.append(dict(model=model, k=k, method=arm, subset=scope, project=project,
                                               n=int(counts[j]), hit=int(hits[j]), available=int(avail[j]),
                                               without_code=int(no_code[j])))
                for baseline, outcome in product(ARMS[1:], OUTCOMES):
                    differences = aggregates["chain-kg"][outcome] - aggregates[baseline][outcome]
                    left, right = observations["chain-kg"], observations[baseline]
                    field = "correct" if outcome == "correct" else "any_gold_in_candidates"
                    paired = Counter((bool(left[key][field]), bool(right[key][field])) for key in selected)
                    assert differences.sum() == paired[True, False] - paired[False, True]
                    if outcome == "correct":
                        expected = frozen["contrast"][f"{model}/{k}/{baseline}"][scope]
                        assert (paired[True, True], paired[True, False], paired[False, True], paired[False, False]) == tuple(
                            expected.get(name, 0) for name in ("ambos", "só grafo", "só comparador", "nenhum"))
                    for estimand, result in bootstrap(counts, differences, sampled).items():
                        influence = projects[result.pop("influence_index")]
                        contrasts.append(dict(model=model, k=k, baseline=baseline, subset=scope,
                                              outcome=outcome, weighting=estimand, n=len(selected),
                                              projects=len(projects), both=paired[True, True],
                                              kg_only=paired[True, False], baseline_only=paired[False, True],
                                              neither=paired[False, False],
                                              projects_kg=int((differences > 0).sum()),
                                              projects_baseline=int((differences < 0).sum()),
                                              projects_tie=int((differences == 0).sum()),
                                              influence_project=influence, **result))
    assert len(conditions) == 320 and len(contrasts) == 960
    assert sum(r["n"] for r in conditions if r["subset"] == "total") == 60_320
    return conditions, contrasts, by_project, sources


def decimal(value, places=2):
    return f"{value:,.{places}f}".replace(",", "\\,").replace(".", ",")


def latex_tables(conditions, contrasts):
    lines = ["% Gerado por analises/fechamento-dissertacao-20261127/estabilidade.py."]

    def table(caption, columns, header, rows):
        lines.extend([r"\begin{table}[!htbp]", r"\centering\small", r"\setlength{\tabcolsep}{3.2pt}",
                      rf"\caption{{{caption}}}", rf"\begin{{tabular}}{{@{{}}{columns}@{{}}}}",
                      r"\toprule", header + r" \\", r"\midrule"])
        for row in rows:
            lines.append(" & ".join(map(str, row)) + r" \\")
        lines.extend([r"\bottomrule", r"\end{tabular}",
                      r"\fonte{Elaboração própria a partir dos resultados preservados da campanha.}",
                      r"\end{table}", r"\clearpage"])

    lookup = {(r["model"], r["k"], r["method"], r["subset"]): r for r in conditions}
    for model in MODELS:
        rows = []
        for k, arm in product(KS, ARMS):
            r = lookup[model, k, arm, "total"]
            mem = lookup[model, k, arm, "memorial"]["hit"]
            quant = lookup[model, k, arm, "quantitativos"]["hit"]
            rows.append((k, METHOD_NAMES[arm], r["hit"], r["available"], r["wrong"], r["empty"],
                         r["invalid"], f"{mem}/{quant}", decimal(r["calls_mean"]),
                         rf"{decimal(r['tokens_mean'],0)} $\pm$ {decimal(r['tokens_sd'],0)}"))
        table(f"Resultados de {MODEL_NAMES[model]} nas 20 condições.", "rlrrrrrrrr",
              r"$k$ & Método & Hit & Disp. & Fora & Vaz. & Inv. & Mem./Quant. & Cham. & Tokens", rows)

    lines.append(r"\section{Contrastes por reamostragem de obras}\label{sec:ap-resultados-contrastes}")
    lines.append("Cada célula indica a diferença Pipeline KG menos baseline e o intervalo de reamostragem de 95\\%, em pontos percentuais com peso igual por serviço. O arquivo de contrastes reúne também resultados com peso igual por obra, por origem documental e após a retirada dos nove serviços com pendência na referência.")
    lookup = {(r["model"], r["k"], r["baseline"], r["outcome"]): r for r in contrasts
              if r["subset"] == "total" and r["weighting"] == "servico"}
    for outcome, title in (("correct", "Acerto do código final"), ("candidate", "Disponibilidade de código aceitável")):
        rows = []
        for model, k in product(MODELS, KS):
            intervals = []
            for arm in ARMS[1:]:
                r = lookup[model, k, arm, outcome]
                intervals.append(f"{decimal(r['delta'])} [{decimal(r['lo'])}; {decimal(r['hi'])}]")
            rows.append((MODEL_NAMES[model] if k == KS[0] else "", k, *intervals))
        table(title + " por modelo, comparador e limite.", "lrrrr",
              r"Modelo & $k$ & Híbrida & Semântica & Lexical", rows)
    return "\n".join(lines) + "\n"


def main():
    conditions, contrasts, projects, sources = compute()
    for path in (Path(__file__).resolve(), HERE / "dados-consolidados.json"):
        sources[str(path.relative_to(HERE.parent))] = sha256(path.read_bytes()).hexdigest()
    output = HERE / "estabilidade"
    output.mkdir(exist_ok=True)
    for filename, rows in (("condicoes.csv", conditions), ("contrastes.csv", contrasts),
                           ("por-obra.csv", projects)):
        write_csv(output / filename, rows)
    (output / "tabelas.tex").write_text(latex_tables(conditions, contrasts), encoding="utf-8")
    manifest = dict(draws=DRAWS, seed=SEED, numpy=np.__version__, generator="PCG64",
                    sources=sources, conditions=80, paired_comparisons=60,
                    hashes={name: sha256((output / name).read_bytes()).hexdigest()
                            for name in ("condicoes.csv", "contrastes.csv", "por-obra.csv", "tabelas.tex")})
    (output / "manifesto.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
