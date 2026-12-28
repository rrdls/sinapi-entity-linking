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
REGISTER_NAME = "REGISTRO-AVALIACAO-INDEPENDENTE.json"
INPUTS = (
    f"avaliacao/{REGISTER_NAME}", "avaliacao/configuracao.json",
    "avaliacao/entradas.jsonl", "avaliacao/gold.json", "avaliacao/servicos.json",
    "avaliacao/proveniencia.json", "avaliacao/documentos.json",
    "avaliacao/atributos-a02/referencias-a02.json",
    "avaliacao/atributos-a02/mapas-atributos-a02.json",
    "avaliacao/atributos-a02/manifesto-atributos-a02.json",
    "catalogo/catalogo-graphdb.jsonld.gz", "catalogo/catalogo-indice.jsonld.gz",
    "catalogo/grafo.nq.gz",
)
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
        "inputs": {name: digest_file(fixture / name) for name in INPUTS},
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
