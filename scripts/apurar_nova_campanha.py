"""Valida a campanha identificada e reapura seus resultados sem inferências."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
import gzip
from itertools import combinations, pairwise, product
import json
import re
from pathlib import Path
from shutil import copyfile, copyfileobj
from statistics import mean, median
import sys

ROOT = Path(__file__).resolve().parents[1]
HISTORICAL = ROOT / "analises/apuracao-integrada-campanha-definitiva"
sys.path[:0] = [str(ROOT / "src"), str(HISTORICAL)]
import extrair
from agregar import available, hit, outcome_summary, pair_stats, transitions
from etapas import ROUTES, classify_stage, inspect_routes
from evaluation_kg.benchmark_artifacts import atomic_json, current_result, digest_file, plan_inputs
from evaluation_kg.campaign_consumption import attributed_usage, consumption, methodological_tokens, usage_detail
from evaluation_kg.campaign_freeze import INPUTS, LIMITS, METHODS, indexed, read_fixture, read_json
from evaluation_kg.campaign_integrity import content_links, receipt_inventory, reference_path
from evaluation_kg.evaluator import evaluate_single
from evaluation_kg.service_decisions import _decision, inadmissible_codes

sys.path.append(str(ROOT / "scripts"))
from apurar_consumo_fisico import measure


def csv_rows(path, entries):
    rows = list(entries)
    if not rows:
        return
    keys = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)


def manifest_tree(folder):
    with (folder / "MANIFESTO-SHA256.txt").open("w", encoding="utf-8") as stream:
        for path in sorted(folder.rglob("*")):
            if path.is_file() and path.name != "MANIFESTO-SHA256.txt":
                stream.write(f"{digest_file(path)}  {path.relative_to(folder).as_posix()}\n")


def iter_condition(campaign, frozen, chunks, gold, *, result_ids=None):
    if result_ids is None:
        result_ids = chunks.keys()
    seen = set()
    expected_dirs = set()
    for condition in frozen["conditions"]:
        slug, method, k = (condition[key] for key in ("model_slug", "method", "k"))
        key = slug, k, method
        if key in seen:
            raise ValueError(f"Condição duplicada: {key}")
        seen.add(key)
        family = "chain-kg" if method == "chain-kg" else "baseline"
        folders = list((campaign / slug / family / "results").glob(f"*-{method}-k{k}"))
        if len(folders) != 1:
            raise ValueError(f"Condição ausente ou duplicada: {key}")
        folder = folders[0]
        expected_dirs.add(folder)
        manifest = read_json(folder / "manifest.json")
        settings = manifest["settings"]
        if (settings.get("campaign_id") != frozen["campaign_id"]
                or settings.get("model_slug") != slug or settings.get("arm") != method
                or settings.get("candidate_k") != k or manifest["final_top_k"] != 1
                or settings["modelo"] != frozen["settings"]["modelos"][slug]
                or settings["sinapi_classes"] != frozen["settings"]["classes"]
                or settings["registro_sha256"] != frozen["inputs"][
                    "avaliacao/REGISTRO-AVALIACAO-INDEPENDENTE.json"]):
            raise ValueError(f"Configuração divergente: {key}")
        expected = plan_inputs(chunks.values(), gold, settings | {"attempt": manifest.get("attempt")})
        found = {path.stem for path in folder.glob("*.json")} - {"manifest", "report", "analysis_report"}
        if manifest["inputs"] != expected or found != result_ids:
            raise ValueError(f"Manifesto ou serviços divergentes: {key}")
        yield key, folder, expected
    if len(seen) != 80 or expected_dirs != {p.parent for p in campaign.glob("*/*/results/*/*.json")}:
        raise ValueError("A matriz de resultados contém condições inesperadas ou ausentes")


def individual(record, condition, item, acceptable, measurements=None):
    candidate_codes = [str(c.get("code", c.get("codigo_sinapi"))) for c in item.get("candidates", [])]
    if (len(candidate_codes) > condition["k"] or len(candidate_codes) != len(set(candidate_codes))
            or any(c in {"", "None"} for c in candidate_codes)):
        raise ValueError("Lista de candidatos inconsistente")
    first = next((i for i, c in enumerate(candidate_codes, start=1) if c in acceptable), None)
    outcome, selected = _decision(record)
    if outcome == "answered":
        outcome = "correct" if selected in acceptable else "incorrect"
    rejected = inadmissible_codes(item)
    if outcome == "invalid_output" and rejected:
        allowed = True
    else:
        allowed = outcome in {"correct", "incorrect", "empty"}
    if not allowed or (outcome == "correct" and first is None):
        raise ValueError("Decisão e disponibilidade inconsistentes")
    usage = record["token_usage"]
    calls = usage["calls"]
    usable = [c for c in calls if c["has_usage"]]
    totals = {field: sum(c[field] for c in usable) for field in extrair.TOKEN_FIELDS} if usable else None
    if len(calls) != usage["call_count"] or len(usable) != usage["calls_with_usage"] or totals != usage["totals"]:
        raise ValueError("Consumo incoerente com os registros individuais")
    if measurements is None:
        measurements = [(call["step"], {field: call[field] for field in extrair.TOKEN_FIELDS}
                         if call["has_usage"] else {}) for call in calls]
    if Counter(step for step, _ in measurements) != Counter(call["step"] for call in calls):
        raise ValueError("Atribuição das chamadas diverge dos recibos interpretados")
    detail = usage_detail(measurements)
    return detail | {
        "outcome": outcome, "inadmissible_codes": rejected, "selected": [selected] if selected else [], "candidates": candidate_codes,
        "first_acceptable_rank": first, "calls": len(calls), "calls_with_usage": detail["calls_with_any_tokens"], "token_fields": detail["methodological_token_sums"],
        "calls_by_step": [[step, methodological_tokens(fields)["total_tokens"]] for step, fields in measurements if fields],
        "reason_empty": ("sem_candidatos" if not candidate_codes else "selecao_vazia") if outcome == "empty" else None,
    }


def aggregate(matrix, services, entries, output):
    ids = sorted(services)
    lengths = {i: len(re.findall(r"\w+", entries[i]["text"])) for i in ids}
    groups = defaultdict(list)
    origins = defaultdict(list)
    for i in ids:
        service = services[i]
        origins[service["origin"]].append(i)
        for key, label in (("project", "obra"), ("origin", "origem"), ("sinapi_class", "classe")):
            groups[label, service[key]].append(i)
        groups["referencia", "unitaria" if len(service["codes"]) == 1 else "multipla"].append(i)
    for origin, subset in origins.items():
        midpoint = median(lengths[i] for i in subset)
        for i in subset:
            groups["extensao", f"{origin}/{'ate' if lengths[i] <= midpoint else 'acima'}"].append(i)
    summaries, cuts, paired, changes, diagnostics, routes, comparisons = [], [], [], [], [], [], []
    steps, exposed, equal_baselines, all_model_lists, loss_decisions = [], [], [], [], []
    operation_usage, grouped_losses = [], []
    condition_metrics = {}
    for (model, k, method), rows in sorted(matrix.items()):
        tag = dict(modelo=model, k=k, metodo=method)
        values = list(rows.values())
        cell = outcome_summary(values) | consumption(values)
        condition_metrics[model, k, method] = cell
        summaries.append(tag | cell)
        cuts.extend(tag | {"tipo": label, "recorte": group} | outcome_summary([rows[i] for i in subset])
                    for (label, group), subset in sorted(groups.items()))
        if method != "chain-kg":
            continue
        stage_counts = {key: sum(bool(row["intermediate"][key]["hits"]) for row in values)
                        for key in ("sinapi_class_hit", "functional_group_hit", "caderno_hit", "component_hit")}
        principal = [r["attributes"] for r in values if r["gold_attribute_coverage"] == "annotated"]
        conditioned = [r["attributes_top1"] for r in values if r["attributes_top1"]["evaluated"]]
        excess = [r["attributes"]["fp"] for r in values if r["empty_gold_attributes"]]
        row = tag | stage_counts | {"avaliados": len(values), "mapa_gold_vazio": len(excess),
                                     "servicos_com_excesso": sum(v > 0 for v in excess)}
        for label, pool in (("principal", principal), ("condicionado", conditioned)):
            row[f"n_{label}"] = len(pool)
            row.update({f"{metric}_{label}_macro": mean(r[metric] for r in pool) if pool else None
                        for metric in ("precision", "recall", "f1")})
            row.update({f"{metric}_{label}": sum(r[metric] for r in pool) for metric in ("tp", "fp", "fn")})
        diagnostics.append(row)
        losses = Counter(r["loss"] for r in values if not hit(r))
        if sum(losses.values()) != cell["n"] - cell["acertos"]:
            raise ValueError("Categorias e contagens de insucessos divergentes")
        routes.append(tag | dict(losses))
        grouped_losses.append(tag | dict(
            selecoes_iniciais=sum(losses[stage] for stage in ROUTES),
            recuperacao_posterior=sum(losses[stage] for stage in (
                "conflito de atributos observado", "recuperação anterior ao pool global", "corte global",
            )), decisao_final=losses["decisão final"], sem_rota_inicial=losses["sem caminho no catálogo"],
            total=sum(losses.values()),
        ))
        step_usage = defaultdict(list)
        for identifier, entry in rows.items():
            for stage, tokens in entry["calls_by_step"]:
                step_usage[stage].append((identifier, tokens))
        for stage, pairs in sorted(step_usage.items()):
            total = sum(value for _, value in pairs)
            operation_usage.append(tag | dict(etapa=stage, servicos=len({i for i, _ in pairs}),
                                              chamadas=len(pairs), tokens=total,
                                              parcela=total / cell["total_tokens_total"] if cell["total_tokens_total"] else None))
        for stage in ROUTES:
            examined, lost, empty = map(sum, zip(*(classify_stage(stage, r) for r in values)))
            steps.append(tag | dict(etapa=stage, chegaram_com_rota=examined, perderam_ultima_rota=lost,
                                    perda_selecao_vazia=empty, taxa=lost / examined if examined else None))
        for entry in values:
            if available(entry) and not hit(entry):
                loss_decisions.append(tag | {field: entry[field] for field in (
                    "id", "outcome", "reason_empty", "selected", "candidates", "first_acceptable_rank", "trace_path")})
            if k == 15:
                exposed.extend(tag | dict(id=entry["id"], ramo=n) | branch
                               for n, branch in enumerate(entry["exposure"], start=1))
    for model, k, method in sorted(matrix):
        left, right = matrix[model, k, "chain-kg"], matrix[model, k, method]
        if method != "chain-kg":
            tags = dict(modelo=model, k=k, baseline=method)
            pair = pair_stats(left, right, ids)
            common = [i for i in ids if available(left[i]) and available(right[i])]
            only_kg = [i for i in ids if available(left[i]) and not available(right[i])]
            only_base = [i for i in ids if available(right[i]) and not available(left[i])]
            common_gain = sum(hit(left[i]) - hit(right[i]) for i in common)
            exclusive_gain = sum(hit(left[i]) for i in only_kg) - sum(hit(right[i]) for i in only_base)
            if common_gain + exclusive_gain != pair["saldo"]:
                raise ValueError("Saldo por disponibilidade divergente do saldo pareado")
            tkg = condition_metrics[model, k, "chain-kg"]["total_tokens_total"]
            tbase = condition_metrics[model, k, method]["total_tokens_total"]
            difference = tkg - tbase if tkg is not None and tbase is not None else None
            comparisons.append(tags | pair | dict(
                disponibilidade_comum=len(common), disponibilidade_so_kg=len(only_kg),
                disponibilidade_so_baseline=len(only_base), saldo_comum=common_gain, saldo_exclusivo=exclusive_gain,
                razao_tokens=tkg / tbase if difference is not None and tbase else None, diferenca_tokens=difference,
                tokens_por_acerto_liquido=difference / pair["saldo"]
                if difference is not None and pair["saldo"] > 0 else None))
            for label, group, subset in [("geral", "todos", ids), *(
                (label, group, subset) for (label, group), subset in sorted(groups.items())
            )]:
                paired.append(tags | dict(tipo=label, recorte=group) | pair_stats(left, right, subset))
        for a, b in pairwise(LIMITS):
            if a == k:
                changes.append(dict(modelo=model, metodo=method, k_inicial=a, k_final=b)
                               | transitions(right, matrix[model, b, method], ids))
    models = sorted({key[0] for key in matrix})
    for method in METHODS[1:]:
        for k in LIMITS:
            counts = Counter()
            for identifier in ids:
                entries_by_model = [matrix[model, k, method][identifier] for model in models]
                ordered = {tuple(entry["candidates"]) for entry in entries_by_model}
                sets = {frozenset(sequence) for sequence in ordered}
                counts["iguais"] += len(ordered) == 1
                counts["so_ordem"] += len(sets) == 1 and len(ordered) > 1
                counts["codigos_diferentes"] += len(sets) > 1
                counts["disponibilidade_divergente"] += len({available(entry) for entry in entries_by_model}) > 1
            all_model_lists.append(dict(metodo=method, k=k, n=len(ids)) | dict(counts))
            for model_a, model_b in combinations(models, 2):
                a, b = matrix[model_a, k, method], matrix[model_b, k, method]
                n_equal = sum(a[i]["candidates"] == b[i]["candidates"] for i in ids)
                equal_baselines.append(dict(metodo=method, k=k, modelo_a=model_a, modelo_b=model_b, n=len(ids),
                                           listas_iguais=n_equal))
    dominance = []
    for model in models:
        pool = [row for row in summaries if row["modelo"] == model and row["total_tokens_total"] is not None]
        for a, b in product(pool, repeat=2):
            if (a["acertos"] >= b["acertos"] and a["total_tokens_total"] <= b["total_tokens_total"]
                    and (a["acertos"] > b["acertos"] or a["total_tokens_total"] < b["total_tokens_total"])):
                dominance.append(dict(modelo=model, metodo_dominante=a["metodo"], k_dominante=a["k"],
                                      metodo_dominado=b["metodo"], k_dominado=b["k"]))
    figure_inputs = output / "dados-figuras"
    figure_inputs.mkdir()
    csv_rows(figure_inputs / "hit-k.csv", summaries)
    csv_rows(figure_inputs / "acerto-consumo.csv", summaries)
    csv_rows(figure_inputs / "decomposicao.csv", (r for r in summaries if r["k"] == 15))
    csv_rows(figure_inputs / "contraste-origem.csv", (r | {"comparador": r["baseline"], "origem": r["recorte"]}
             for r in paired if r["tipo"] == "origem" and r["k"] == 15 and r["baseline"] == "hybrid"))
    csv_rows(figure_inputs / "insucessos.csv", (r for r in grouped_losses if r["k"] == 15))
    for name, data in (
        ("matriz-80", summaries), ("resultados-por-recorte", cuts), ("contrastes-pareados", paired),
        ("contrastes-disponibilidade-e-consumo", comparisons), ("transicoes", changes),
        ("diagnosticos-atributos-a02-e-selecoes", diagnostics), ("diagnosticos-perdas", routes),
        ("etapas-taxas-perda", steps), ("exposicao-multirrotulo", exposed), ("listas-baselines", equal_baselines),
        ("insucessos-decisao-final", loss_decisions), ("listas-baselines-quatro-modelos", all_model_lists),
        ("consumo-por-etapa", operation_usage), ("dominancia", dominance),
        ("diagnosticos-perdas-agrupados", grouped_losses),
    ):
        csv_rows(output / f"{name}.csv", data)
    return {"records": sum(len(group) for group in matrix.values()), "conditions": len(matrix),
            "correct": sum(row["acertos"] for row in summaries)}


def collect_evidence(campaign, relative, into):
    path = reference_path(campaign, relative)
    target = into / relative
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    copyfile(path, target)


def export_case(campaign, output, row, references):
    collect_evidence(campaign, row["result_path"], output)
    collect_evidence(campaign, references["trace"], output)
    trace = read_json(campaign / references["trace"])
    for relative in references["attempts"].values():
        receipt = campaign / relative
        for source in receipt.parent.glob(receipt.name.removesuffix("-receipt.json") + "-*"):
            collect_evidence(campaign, source.relative_to(campaign), output)
    journal = trace["retrieval_evidence"]
    refs = [journal] + [s["output"]["precomputed_retrieval"] for s in trace["steps"]
                        if s["step"] == "retrieval_qdrant" and s["output"]]
    journals = {Path("retrieval-audit") / ref["events"] for ref in refs}
    visited = set()
    while journals:
        relative = journals.pop()
        if relative in visited:
            continue
        visited.add(relative)
        collect_evidence(campaign, relative, output)
        with gzip.open(campaign / relative, "rt", encoding="utf-8") as stream:
            for event in map(json.loads, stream):
                for link in content_links(event):
                    collect_evidence(campaign, Path("retrieval-audit") / link["path"], output)
                origin = event.get("origin")
                if event["type"] in ("embedding_logical", "sparql_logical") and origin:
                    journals.add(Path("retrieval-audit/runs") / (origin["run_id"] + ".jsonl.gz"))


def reapure(campaign, fixture, output, export_ids=()):
    _, _, rows = read_fixture(fixture)
    frozen = read_json(campaign / "configuracao-nova.json")
    if not frozen.get("campaign_id") or frozen.get("format") != "costlink-campaign-v1":
        raise ValueError("A apuração requer uma campanha com identidade nova")
    if frozen["inputs"] != {name: digest_file(fixture / name) for name in INPUTS}:
        raise ValueError("Os insumos de apuração não correspondem aos insumos congelados")
    chunks = {r["chunk"]["chunk_id"]: r["chunk"] for r in rows}
    gold = {r["gold"]["chunk_id"]: r["gold"] for r in rows}
    if sorted(chunks) != frozen["corpus"]["service_ids"] or set(export_ids) - chunks.keys():
        raise ValueError("Serviços divergentes do acervo congelado")
    services = read_json(fixture / "avaliacao/servicos.json")
    a02 = indexed(read_json(fixture / "avaliacao/atributos-a02/referencias-a02.json"))
    output.mkdir(parents=True, exist_ok=False)
    graph_stamp = frozen["graph"]
    snapshot = graph_stamp["kg_snapshot_sha256"]
    graph_archive = campaign / "retrieval-audit" / "objects" / snapshot[:2] / f"{snapshot}.gz"
    with gzip.open(graph_archive, "rb") as source, (output / "grafo.nq").open("wb") as stream:
        copyfileobj(source, stream)
    extrair.WORK = output
    route_map, multiple, _ = extrair.graph_data(graph_stamp, set(frozen["settings"]["classes"]))
    gold_routes = {i: set().union(*(route_map[c] for c in service["codes"])) for i, service in services.items()}
    matrix = defaultdict(dict)
    observed_attempts = {}
    with gzip.open(output / "base-individual.jsonl.gz", "wt", encoding="utf-8") as compact:
        for key, folder, plan in iter_condition(campaign, frozen, chunks, gold):
            model, k, method = key
            for identifier, expected in plan.items():
                path = folder / f"{identifier}.json"
                refs = {}
                record = current_result(path, identifier, expected, evidence_out=refs)
                if not record or record["status"] != "success":
                    raise ValueError(f"Resultado ausente, inválido ou com falha técnica: {key}/{identifier}")
                if (record["input_origin"] != services[identifier]["origin"]
                        or record["source_project"] != services[identifier]["project"]
                        or record["region"] != services[identifier]["region"]
                        or (method == "chain-kg" and record["kg_snapshot_sha256"] != snapshot)
                        or (method != "chain-kg" and record["collection_name"] != frozen["collection"])):
                    raise ValueError(f"Proveniência do resultado divergente: {key}/{identifier}")
                for attempt, relative in refs["attempts"].items():
                    previous = observed_attempts.setdefault(attempt, relative)
                    if previous != relative:
                        raise ValueError(f"Tentativa duplicada em recibos diferentes: {attempt}")
                item = record["pipeline_result"][0] if record["pipeline_result"] else {}
                acceptable = set(services[identifier]["codes"])
                row = individual(record, expected["condition"], item, acceptable, attributed_usage(campaign, refs)) | {
                    "id": identifier, "model": model, "k": k, "arm": method,
                    "result_path": path.relative_to(campaign).as_posix(), "trace_path": refs["trace"],
                    "http_attempt_ids": sorted(refs["attempts"]), "acceptable_codes": sorted(acceptable),
                }
                if method == "chain-kg":
                    metrics = evaluate_single(record | {"gold_items": a02[identifier]["gold_items"]})
                    row.update(inspect_routes(item, gold_routes[identifier], acceptable, available(row), hit(row)))
                    row.update(intermediate={f"{name}_hit": metrics[f"{name}_hit"] for name in extrair.FIELDS},
                               attributes=metrics["extraction"], attributes_top1=metrics["extraction_component_top1"],
                               empty_gold_attributes=metrics["explicit_empty_gold_attributes"],
                               gold_attribute_coverage=metrics["gold_attribute_coverage"])
                    row["exposure"] = []
                    if k == 15:
                        for branch in item.get("component_branches", []):
                            group = branch.get("grupo_funcional_id") if branch.get("used_functional_group_filter") else None
                            key_tuple = group, branch["caderno"], branch["normalized_component"]
                            row["exposure"].append({"grupo": group, "caderno": key_tuple[1], "componente": key_tuple[2],
                                                    "codigos": sorted(multiple.get(key_tuple, ()))})
                matrix[key][identifier] = row
                compact.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                if identifier in export_ids:
                    export_case(campaign, output / "evidencias", row, refs)

    summary = aggregate(matrix, services, chunks, output)
    if summary["records"] != 68960 or summary["conditions"] != 80:
        raise ValueError("Campanha incompleta")
    receipts = [
        {"attempt_id": item["attempt_id"], "receipt_path": relative, "call_id": item["call_id"],
         "response_id": item.get("response_id"), "status": item.get("http"), "failure": item.get("failure"),
         "transport_error": item.get("transport_error"), "physical_send_outcome": item.get("physical_send_outcome"),
         "linked": linked, "receipt_sha256": digest_file(campaign / relative)}
        for relative, item, linked in receipt_inventory(campaign, frozen["campaign_id"], observed_attempts)
    ]
    physical = measure(campaign)
    csv_rows(output / "indice-http.csv", receipts)
    csv_rows(output / "indice-bruto.csv", ({"path": path.relative_to(campaign).as_posix(),
                                         "size": path.stat().st_size}
                                        for path in sorted(campaign.glob("retrieval-audit/**/*")) if path.is_file()))
    atomic_json(output / "consumo-fisico.json", json.loads(json.dumps(physical, default=str)))
    atomic_json(output / "sumario.json", summary | {"campaign_id": frozen["campaign_id"]})
    for path in ("servicos.json", "entradas.jsonl", "proveniencia.json"):
        copyfile(fixture / "avaliacao" / path, output / path)
    atomic_json(output / "dicionario.json", {
        "base-individual.jsonl.gz": {
            "key": ["id", "model", "arm", "k"], "outcome": ["correct", "incorrect", "empty", "invalid_output"],
            "inadmissible_codes": "códigos indicados pelo modelo e rejeitados pelo programa",
            "token_field_coverage": "chamadas com valor conhecido em cada campo",
            "reported_token_sums": "somas observadas por campo, sem imputação dos valores ausentes",
            "methodological_token_sums": "somas com dados disponíveis, segundo a Seção 6.5.4",
            "reason_empty": ["sem_candidatos", "selecao_vazia", None],
            "first_acceptable_rank": "posição iniciada em 1 ou ausência (null)",
            "result_path": "caminho relativo à raiz da campanha", "trace_path": "respectivo rastro relativo",
            "http_attempt_ids": "tentativas físicas referenciadas, inclusive tentativas malsucedidas",
            "route_sizes": "rotas antes da seleção e após cada uma das quatro seleções", "loss": "categoria diagnóstica",
            "attributes": "diagnóstico de atributos A02 na ramificação principal",
            "attributes_top1": "diagnóstico condicionado conforme a elegibilidade A02",
        },
        "indice-http.csv": "Recibos físicos. Tentativas lógicas de retomada constam em reuses.jsonl.",
        "indice-bruto.csv": "Caminhos e tamanhos dos diários e objetos compactados do acervo da campanha.",
        "transicoes.csv": "Combinações pareadas do serviço, modelo, método e limites consecutivos.",
    })
    manifest_tree(output)
    return summary


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("campanha", type=Path)
    parser.add_argument("publicacao_definitiva", type=Path)
    parser.add_argument("saida", type=Path)
    parser.add_argument("--evidencias-servico", action="append", default=[])
    args = parser.parse_args()
    print(json.dumps(reapure(args.campanha.resolve(), args.publicacao_definitiva.resolve(),
                            args.saida.resolve(), set(args.evidencias_servico)), ensure_ascii=False))


if __name__ == "__main__":
    main()
