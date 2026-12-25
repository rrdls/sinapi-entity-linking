"""Confere as 80 condições arquivadas e o mapeamento sem consultar serviços externos."""

from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
from itertools import product
import json
from math import isclose
from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "avaliacao"
APURACAO = EVAL / "apuracao"
MAPPING = ROOT / "mapeamento"
MODELS = ("gemini", "nano", "qwen", "inkling")
METHODS = ("chain-kg", "dense", "sparse", "hybrid")
LIMITS = (5, 10, 15, 20, 25)


def read_json(path):
    return json.loads(path.read_bytes())


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def file_sha(path):
    with path.open("rb") as stream:
        return sha256(stream.read()).hexdigest()


def verify_mapping():
    entries = read_json(MAPPING / "Manifesto-SHA256.json")
    for filename, digest in entries.items():
        assert file_sha(MAPPING / filename) == digest, filename
    queries = read_json(MAPPING / "14-Indice-das-consultas.json")
    provenance = csv_rows(MAPPING / "13-Proveniencia-das-ocorrencias.csv")
    triage = csv_rows(MAPPING / "05-Decisoes-de-triagem.csv")
    eligibility = csv_rows(MAPPING / "06-Decisoes-de-elegibilidade.csv")
    matrix = csv_rows(MAPPING / "08-Matriz-comparativa-trabalhos-relacionados.csv")
    results = csv_rows(MAPPING / "Dados-extraidos/resultados-quantitativos.csv")
    assert len(queries) == 13 and len(provenance) == 350 and len(triage) == 244
    assert {row["record_id"] for row in triage} == {row["record_id"] for row in provenance}
    assert Counter(row["decision"] for row in triage) == {"include": 10, "exclude": 188, "unsure": 46}
    assert len(eligibility) == 56
    assert Counter(row["decision"] for row in eligibility) == {
        "include": 24, "exclude": 22, "not_retrieved": 10,
    }
    flow = read_json(MAPPING / "04-Fluxo-da-selecao.json")
    for stage, rows in (("title_abstract", triage), ("full_text", eligibility)):
        assert Counter(row["decision"] for row in rows) == Counter(flow["by_stage"][stage]["decisions"])
        reasons = Counter(row["criterion"] for row in rows if row["decision"] == "exclude")
        assert reasons == flow["by_stage"][stage]["exclusion_reasons"]
    assert flow["by_stage"]["full_text"]["exclusion_reasons"] == {"IC1": 5, "IC2": 8, "IC3": 3, "EC1": 6}
    review = read_json(MAPPING / "20-Decisoes-finais-de-elegibilidade.json")
    eligibility_by_id = {row["record_id"]: row for row in eligibility}
    for decision in review["decisoes"]:
        row = eligibility_by_id[decision["record_id"]]
        assert decision["evidence_status"] == "insufficient"
        assert all(row[field] == decision[field] for field in ("decision", "criterion", "reason", "evidence"))
    included = {row["record_id"] for row in eligibility if row["decision"] == "include"}
    assert len(matrix) == len(included) == 24 and {row["Publicação"] for row in matrix} == included
    assert len(results) == 303 and len({row["publicacao"] for row in results}) == 21
    print("Mapeamento externo: 13 consultas, 46 textos avaliados, 22 exclusões e 24 inclusões.")


def verify_artifacts():
    for line in (APURACAO / "entrega.sha256").read_text().splitlines():
        digest, filename = line.split(maxsplit=1)
        assert file_sha(APURACAO / filename) == digest, filename
    config_path = EVAL / "configuracao.json"
    configuration_source = "dados-locais/campanha-costlink-corrigida/configuracao-nova.json"
    sources_by_path = {r["artefato"]: r for r in csv_rows(APURACAO / "fontes-manifestos-sha256.csv")}
    assert file_sha(config_path) == sources_by_path[configuration_source]["sha256"]

    config = read_json(config_path)
    implementation = dict(config["implementation"])
    implementation["src/disambiguation_prompt_common.py"] = config["current_input_parser_sha256"]
    for filename, digest in implementation.items():
        assert file_sha(ROOT / filename) == digest, filename
    register = EVAL / "REGISTRO-AVALIACAO-INDEPENDENTE.json"
    expected_register = config["current_input_register"]
    assert file_sha(register) == expected_register
    runner_register = ROOT / "analises/refinamento-pipeline-30-obras-20261128" / register.name
    assert file_sha(runner_register) == expected_register

    record = read_json(register)
    sources = [*record["base_documental"].values(), record["acervo"]["encerramento"]]
    for work in record["acervo"]["obras"].values():
        for group in work["origens"].values():
            sources.extend(group[k] for k in ("entradas", "integracao", "gold"))
    with tarfile.open(EVAL / "insumos-execucao.tar.gz") as archive:
        for source in sources:
            with archive.extractfile(source["caminho"]) as stream:
                assert sha256(stream.read()).hexdigest() == source["sha256"], source["caminho"]
    for filename, expected in (
        ("grafo.nq.gz", config["graph"]["kg_snapshot_sha256"]),
        ("snapshot/catalogo.nq.gz", "d3e1176943c2911edec351b47cc596a015d82c801ae1b7461a4c0db59f79af84"),
    ):
        with gzip.open(ROOT / "catalogo" / filename, "rb") as stream:
            lines = sorted(line.rstrip(b"\r\n") for line in stream if line.strip())
        digest = sha256()
        for line in lines:
            digest.update(line)
            digest.update(b"\n")
        assert digest.hexdigest() == expected, filename
    with gzip.open(ROOT / "catalogo/catalogo-indice.jsonld.gz", "rb") as stream:
        assert sha256(stream.read()).hexdigest() == config["index"]["seed"]["kg_sha256"]
    prefix = "dados-locais/campanha-costlink-corrigida/"
    conditions = {
        "condicoes/" + name.removeprefix(prefix): row
        for name, row in sources_by_path.items()
        if name.startswith(prefix) and name.endswith(("/manifest.json", "/report.json"))
    }
    assert len(conditions) == 160
    with tarfile.open(EVAL / "condicoes.tar.gz") as archive:
        assert sorted(archive.getnames()) == sorted(conditions)
        for member in archive:
            expected = conditions[member.name]
            with archive.extractfile(member) as stream:
                assert member.size == int(expected["bytes"]), member.name
                assert sha256(stream.read()).hexdigest() == expected["sha256"], member.name


def verify_campaign():
    services = read_json(EVAL / "servicos.json")
    assert len(services) == 862
    assert len({item["project"] for item in services.values()}) == 30
    entries = [json.loads(line) for line in (EVAL / "entradas.jsonl").read_bytes().splitlines()]
    assert len(entries) == len(services) and {row["chunk_id"] for row in entries} == services.keys()
    prefix = "Serviço-alvo: "
    context_header = "\nContexto documental:\n"
    with_context = 0
    for row in entries:
        text = row["text"]
        assert text.startswith(prefix), row["chunk_id"]
        target, separator, context = text.removeprefix(prefix).partition(context_header)
        assert target.strip(), row["chunk_id"]
        if separator:
            assert target in context, row["chunk_id"]
            with_context += 1
        else:
            assert "Contexto documental:" not in target, row["chunk_id"]
    assert with_context == 820
    outcomes = Counter()
    rows_by_condition = defaultdict(dict)
    with gzip.open(APURACAO / "base-individual.csv.gz", "rt", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            condition = row["modelo"], row["metodo"], int(row["k"])
            identifier = row["id"]
            group = rows_by_condition[condition]
            assert identifier not in group
            service = services[identifier]
            acceptable = set(service["codes"])
            assert set(row["padrao_referencia"].split("|")) == acceptable
            assert row["obra"] == service["project"] and row["origem"] == service["origin"]
            candidates = row["candidatos_ordenados"].split("|") if row["candidatos_ordenados"] else []
            assert len(candidates) == len(set(candidates)) <= condition[2]
            code = row["selecionado"]
            if code:
                assert code in candidates
            hit = code in acceptable
            outcome = "correct" if hit else ("incorrect" if code else "empty")
            assert outcome == row["desfecho"], (condition, identifier)
            rank = next((i for i, code in enumerate(candidates, 1) if code in acceptable), None)
            assert row["primeira_posicao_aceitavel"] == (str(rank) if rank is not None else "")
            group[identifier] = (hit, rank is not None, int(row["total_tokens"]), int(row["chamadas_atribuidas"]))
            outcomes[outcome] += 1
    assert set(rows_by_condition) == set(product(MODELS, METHODS, LIMITS))
    assert all(set(rows) == set(services) for rows in rows_by_condition.values())
    assert outcomes == {"correct": 51440, "incorrect": 5452, "empty": 12068}
    matrix = csv_rows(APURACAO / "matriz-80.csv")
    assert len(matrix) == 80
    for row in matrix:
        records = rows_by_condition[row["modelo"], row["metodo"], int(row["k"])]
        hit, recall, tokens, calls = map(sum, zip(*records.values()))
        fields = ("acertos", "disponiveis", "total_tokens_total", "chamadas_atribuidas")
        assert tuple(int(row[field]) for field in fields) == (hit, recall, tokens, calls)
        assert isclose(float(row["hit_1"]), hit / 862)
        assert isclose(float(row["candidate_recall"]), recall / 862)
    wins = Counter()
    comparisons = csv_rows(APURACAO / "Tabela-52.csv")
    assert len(comparisons) == 60
    for row in comparisons:
        model, method, limit = row["modelo"], row["comparador"], int(row["k"])
        kg = rows_by_condition[model, "chain-kg", limit]
        baseline = rows_by_condition[model, method, limit]
        pairs = Counter((kg[s][0], baseline[s][0]) for s in kg)
        for pair, field in zip(product((True, False), repeat=2), ("ambos", "so_kg", "so_comparador", "nenhum")):
            assert pairs[pair] == int(row[field])
        delta = pairs[True, False] - pairs[False, True]
        assert isclose(delta * 100 / 862, float(row["delta_pp"]))
        wins[1 if delta > 0 else -1 if delta < 0 else 0] += 1
    assert wins == {1: 55, -1: 5}
    a02 = EVAL / "atributos-a02"
    revised = read_json(a02 / "manifesto-atributos-a02.json")
    original = a02 / "origem-apuracao"
    source = "dados-locais/apuracao-integrada-campanha-definitiva/entrega/"
    for name in ("LEIA-ME.md", "entrega.sha256"):
        assert file_sha(original / name) == revised["fontes_sha256"][source + name], name
    for line in (original / "entrega.sha256").read_text().splitlines():
        digest, filename = line.split(maxsplit=1)
        folder = original if filename == "LEIA-ME.md" else APURACAO
        assert file_sha(folder / filename) == digest, filename
    original = {row["chunk_id"]: row["gold_items"] for row in read_json(EVAL / "gold.json")}
    revised_rows = {row["chunk_id"]: row["gold_items"] for row in read_json(a02 / "referencias-a02.json")}
    assert original.keys() == revised_rows.keys() == services.keys()
    assert revised["pares_revisados"] == 872 and revised["acertos_preservados"] == outcomes["correct"]
    for item, files in revised["artefatos_sha256"].items():
        path = a02 / item
        if path.is_file() and isinstance(files, str):
            assert file_sha(path) == files, item
    print("Campanha: 80 condições, 68.960 resultados, 60 contrastes (55 favoráveis e 5 desfavoráveis).")
    print("Grafo, código congelado, apuração e referência de atributos A02 conferidos.")


if __name__ == "__main__":
    verify_artifacts()
    verify_campaign()
    verify_mapping()
