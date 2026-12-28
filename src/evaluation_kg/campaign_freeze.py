"""Identify the definitive inputs and freeze a new instrumented execution."""

import gzip
import json
import platform
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from importlib.metadata import PackageNotFoundError, version
from itertools import product
from pathlib import Path
from uuid import uuid4

from evaluation_kg.benchmark_artifacts import atomic_json, digest_file

METHODS = ("chain-kg", "hybrid", "dense", "sparse")
LIMITS = (5, 10, 15, 20, 25)
PILOT_SERVICES = frozenset({"ind-lins-escola-mem-S18-U01", "indep-parnaiba-joaz-rabelo-quant-hidro-af-16"})
REGISTER_NAME = "REGISTRO-AVALIACAO-INDEPENDENTE.json"
DEFINITIVE_SOURCE = "41815437a0c5aca5e027fc0b1f939a0f16c6907b"

# SHA-256 dos blobs Git da tag avaliacao-definitiva-2026-12-25.
DEFINITIVE_INPUTS = {
    "avaliacao/REGISTRO-AVALIACAO-INDEPENDENTE.json": "f66c59c5697574e39d1716fb051aaad384d217ca36437bae8be5e37292756c43",
    "avaliacao/configuracao.json": "b1c5bf4b3908c3be6f716fee2a3583f6f125163d88674611792d4fc238605c19",
    "avaliacao/entradas.jsonl": "264cb5d8494ae71d71e22dcdf97d983ebf0e7cf2de1ba100442c702334b20499",
    "avaliacao/gold.json": "a97967e36a3b49a060fcdc0cfc90c6a2e2391a3ecacf61a7944653e02a02921d",
    "avaliacao/servicos.json": "15b9627d177640a4db37914ee9c49e7302da778e495c3a3b36587101cc2a26f0",
    "avaliacao/proveniencia.json": "8c88278f7fe0df98de21bd8f3e295b0cecb5d6e8101f986106af29db4a182f9f",
    "avaliacao/documentos.json": "b5cbb6764819af7b94997a13eeec4dfca47997caac9af3fe39526cb55f14466d",
    "avaliacao/atributos-a02/referencias-a02.json": "d1e609200f59e77f58b581d17d4806013a631de36599633e56b1d556c7e4a8ad",
    "avaliacao/atributos-a02/mapas-atributos-a02.json": "bfb63cc78b82bd6304f96135178cf553b1441126161b8893f117375db5d5b551",
    "avaliacao/atributos-a02/manifesto-atributos-a02.json": "50f49c5e9c41e32cb4ac3344188debe7f03fd7fca2d2bb26022669f061ce0a89",
    "catalogo/catalogo-graphdb.jsonld.gz": "83cc78c4e8ea52b54494edf9974933ce77ab898497b571fa3c6814da356b806b",
    "catalogo/catalogo-indice.jsonld.gz": "f320afa6fc1664925f59ef6460252494d047656c4b0c8d90b4cccf8d994dc08d",
    "catalogo/grafo.nq.gz": "4ef0cfd4858f79f24d185d6e1ec092d1a37806fa65187249e2792f9476d1f40d",
}
INPUTS = tuple(DEFINITIVE_INPUTS)
CODE_DIRS = ("src", "scripts", "analises/campanha-gemini-20261126", "analises/campanha-modelos-20261126",
             "analises/refinamento-pipeline-30-obras-20261128", "analises/selecao-classe-sinapi-20261124",
             "analises/apuracao-integrada-campanha-definitiva")


def read_json(path):
    return json.loads(path.read_bytes())


def json_lines(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def indexed(entries):
    rows = {row["chunk_id"]: row for row in entries}
    if len(rows) != len(entries):
        raise ValueError("Identificador de serviço duplicado no acervo")
    return rows


def codes(reference):
    return {str(option["code"]) for item in reference["gold_items"]
            for option in item["gold_disambiguation"]}


def read_fixture(fixture):
    for name, expected in DEFINITIVE_INPUTS.items():
        if digest_file(fixture / name) != expected:
            raise ValueError(f"Insumo divergente da publicação {DEFINITIVE_SOURCE}: {name}")
    folder = fixture / "avaliacao"
    registered = read_json(folder / REGISTER_NAME)
    config = read_json(folder / "configuracao.json")
    settings = registered["configuracao"]
    registered_digest = digest_file(folder / REGISTER_NAME)
    if registered_digest != config["current_input_register"]:
        raise ValueError("O registro do acervo diverge da configuração definitiva")
    if (tuple(settings["metodos"]) != METHODS or tuple(settings["k"]) != LIMITS
            or set(settings["modelos"]) != {"nano", "gemini", "qwen", "inkling"}
            or len(set(settings["classes"])) != 11 or settings["condicoes"] != 80
            or settings["registros_planejados"] != 68960):
        raise ValueError("A matriz não corresponde ao delineamento congelado")

    chunks = indexed(json_lines(folder / "entradas.jsonl"))
    gold = indexed(read_json(folder / "gold.json"))
    provenance = indexed(read_json(folder / "proveniencia.json"))
    info = read_json(folder / "servicos.json")
    a02 = indexed(read_json(folder / "atributos-a02/referencias-a02.json"))
    if len(chunks) != 862 or not (chunks.keys() == gold.keys() == provenance.keys() == info.keys() == a02.keys()):
        raise ValueError("Identificação ou total de serviços divergente")
    works = defaultdict(list)
    for identifier, chunk in chunks.items():
        entry = info[identifier]
        if (entry["origin"] != chunk["input_origin"] or entry["project"] != provenance[identifier]["obra"]
                or not codes(gold[identifier]) or codes(gold[identifier]) != set(entry["codes"])
                or codes(gold[identifier]) != codes(a02[identifier])):
            raise ValueError(f"Metadados ou códigos aceitáveis divergentes em {identifier}")
        works[entry["project"]].append({
            "chunk": chunk, "gold": gold[identifier], "project": entry["project"], "region": entry["region"],
        })
    if len(works) != 30 or dict(Counter(c["input_origin"] for c in chunks.values())) != {
        "memorial": 601, "quantitativos": 261,
    }:
        raise ValueError("A composição do acervo diverge do delineamento")
    rows = [items[i] for i in range(max(map(len, works.values()))) for items in works.values() if i < len(items)]
    return registered, config, rows


def frozen_manifest(root, fixture):
    registered, original, rows = read_fixture(fixture)
    with gzip.open(fixture / "catalogo/catalogo-indice.jsonld.gz", "rb") as stream:
        source_digest = file_digest(stream, "sha256").hexdigest()
    if source_digest != original["index"]["seed"]["kg_sha256"]:
        raise ValueError("O insumo arquivado do índice diverge da configuração definitiva")
    with gzip.open(fixture / "catalogo/grafo.nq.gz", "rb") as stream:
        statements = sorted(line.rstrip(b"\r\n") for line in stream if line.strip())
    if (len(statements) != original["graph"]["kg_snapshot_statements"]
            or sha256(b"\n".join(statements) + b"\n").hexdigest() != original["graph"]["kg_snapshot_sha256"]):
        raise ValueError("O N-Quads arquivado diverge da configuração definitiva")
    files = sorted({path for directory in CODE_DIRS for path in (root / directory).rglob("*.py")}
                   | set((root / "dissertacao-nova-versao-template-ufsc/scripts").glob("gerar_figura_*.py"))
                   | {path for path in (root / "requirements.txt", root / "pyproject.toml") if path.is_file()})
    versions = {}
    for name in ("httpx", "pydantic", "jsonschema", "qdrant-client", "fastembed", "snowball",
                 "ollama", "rdflib", "langchain-core", "langchain-openai", "langchain-qdrant", "requests"):
        try:
            versions[name] = version(name)
        except PackageNotFoundError:
            versions[name] = None
    settings = registered["configuracao"]
    pilot = []
    for origin in ("memorial", "quantitativos"):
        eligible = sorted((r for r in rows if r["chunk"]["input_origin"] == origin),
                          key=lambda r: (len(r["chunk"]["text"]), r["chunk"]["chunk_id"]))
        sample = eligible[len(eligible) // 2]
        pilot.append({"service_id": sample["chunk"]["chunk_id"], "origin": origin, "work": sample["project"],
                      "text_characters": len(sample["chunk"]["text"])})
    return {
        "format": "costlink-campaign-v1",
        "settings": settings,
        "conditions": [dict(model_slug=model, model_key=settings["modelos"][model]["model_key"], method=method, k=k)
                       for model, method, k in product(settings["modelos"], METHODS, LIMITS)],
        "corpus": {"works": 30, "services": len(rows), "records": len(rows) * 80,
                   "service_ids": sorted(row["chunk"]["chunk_id"] for row in rows)},
        "inputs": DEFINITIVE_INPUTS.copy(), "definitive_source": DEFINITIVE_SOURCE,
        "graph": original["graph"], "index": original["index"], "collection": original["collection"],
        "implementation": {str(path.relative_to(root)): digest_file(path) for path in files},
        "historical_code_comparison": {
            name: "same" if (root / name).is_file() and digest_file(root / name) == digest else "changed_or_absent"
            for name, digest in original["implementation"].items()
        },
        "runtime": {"python": platform.python_version(), "dependencies": versions},
        "controlled_batch_proposal": pilot,
    }


def validate_infrastructure(graph, index, manifest, collection):
    graph_keys = ("kg_snapshot_sha256", "kg_snapshot_statements", "kg_snapshot_digest_method")
    if any(graph.get(key) != manifest["graph"][key] for key in graph_keys):
        raise ValueError("O grafo em execução diverge do grafo definitivo")
    if index != manifest["index"] or collection != manifest["collection"]:
        raise ValueError("Coleção, semeamento, vetores ou codificador divergem da configuração definitiva")


def freeze_execution(work, manifest, graph, index, collection):
    validate_infrastructure(graph, index, manifest, collection)
    stamp_path = work / "configuracao-nova.json"
    observed = manifest | {"observed_graph": graph}
    if stamp_path.exists():
        old = read_json(stamp_path)
        if not old.get("campaign_id") or old != observed | {"campaign_id": old["campaign_id"]}:
            raise ValueError("A campanha existente tem outra configuração ou identidade")
        return old
    if {path.name for path in work.iterdir()} - {"campaign.lock", "retrieval-audit"}:
        raise ValueError("A nova campanha requer um diretório próprio vazio")
    observed["campaign_id"] = uuid4().hex
    atomic_json(stamp_path, observed)
    return observed
