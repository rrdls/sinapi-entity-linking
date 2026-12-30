"""Identify the definitive inputs and freeze a new instrumented execution."""

import gzip
import json
import platform
import subprocess
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from importlib.metadata import PackageNotFoundError, version
from itertools import product
from pathlib import Path
from uuid import uuid4

from decision_audit import APPROVED_PROFILE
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
PILOT_VALIDATOR_BASE = "ff14f87830ab009b065b9aae6b0f03dcf31abc7a"
PILOT_VALIDATOR_RECORD = "revisao-validador-piloto.json"
PILOT_VALIDATOR_FILES = {
    "src/evaluation_kg/campaign_freeze.py",
    "src/evaluation_kg/campaign_integrity.py",
}
GENERATION_RETRY_BASE = "718c4c4b950e0ffeba2ebec2ef986a10d0f67863"
GENERATION_RETRY_RECORD = "revisao-retentativa-inkling.json"
GENERATION_RETRY_FILES = {
    "src/evaluation_kg/campaign_freeze.py",
    "src/evaluation_kg/campaign_resume.py",
    "analises/refinamento-pipeline-30-obras-20261128/executar_independente.py",
}
QDRANT_VALIDATOR_BASE = "287fab8049536b923fc6aaa0420fd640e106e153"
QDRANT_VALIDATOR_RECORD = "revisao-validador-qdrant.json"
CAMPAIGN_RESUME_FILES = GENERATION_RETRY_FILES | {"src/evaluation_kg/campaign_integrity.py"}
PARALLELISM_BASE = "57ef7953a64fa277abad2dcf9160e23115b4d06a"
PARALLELISM_RECORD = "revisao-paralelismo-campanha.json"
MODEL_CAPACITY_BASE = "11b9b407c94e9454ec50f7f7efdb8eb80b045626"
MODEL_CAPACITY_RECORD = "revisao-capacidade-por-modelo.json"
MODEL_WORKERS = {"gemini": 20, "nano": 12, "inkling": 16, "qwen": 20}
MODEL_BATCH_SIZES = {"gemini": 30, "nano": 16, "inkling": 20, "qwen": 30}
NANO_CAPACITY_BASE = "84fd735293926a52975ae9ef2d690f8323bd1efb"
NANO_CAPACITY_RECORD = "revisao-capacidade-nano.json"
CREDIT_REFRESH_BASE = "f91b57cfe1b7cfc488ee325d763f24fa1f269bc8"
CREDIT_REFRESH_RECORD = "revisao-recarga-campanha.json"
LOST_RESPONSE_BASE = "3580f0c5a7866394eefce38c94ebae4d14162479"
LOST_RESPONSE_RECORD = "revisao-retentativa-transporte.json"
PROVIDER_BLOCK_BASE = "840bb7621e59757ea122599bfd003f611e4e24fa"
PROVIDER_BLOCK_RECORD = "revisao-bloqueio-provedor.json"
BALANCE_RETRY_BASE = "a51938f6c18693203af6c482ed89049d8e1dfef1"
BALANCE_RETRY_RECORD = "revisao-retentativa-saldo.json"
STORAGE_MARGIN_BASE = "171a4aa0282df4c43719d55bc9967e2eb22210fa"
STORAGE_MARGIN_RECORD = "revisao-margem-disco-c.json"
STORAGE_MARGIN_BYTES = 2 * 1024**3
STORAGE_MARGIN_FILES = {
    "src/evaluation_kg/campaign_freeze.py",
    "analises/refinamento-pipeline-30-obras-20261128/executar_independente.py",
}
BALANCE_RETRY_FILES = {
    "src/evaluation_kg/campaign_freeze.py", "src/evaluation_kg/campaign_resume.py",
    "src/evaluation_kg/campaign_integrity.py",
    "analises/refinamento-pipeline-30-obras-20261128/executar_independente.py",
}
PROVIDER_BLOCK_FILES = {
    "src/evaluation_kg/campaign_freeze.py",
    "analises/refinamento-pipeline-30-obras-20261128/executar_independente.py",
}
LOST_RESPONSE_FILES = {
    "src/evaluation_kg/campaign_freeze.py",
    "src/evaluation_kg/campaign_resume.py",
    "src/evaluation_kg/campaign_integrity.py",
    "src/evaluation_kg/benchmark_artifacts.py",
    "analises/refinamento-pipeline-30-obras-20261128/executar_independente.py",
}
CREDIT_REFRESH_FILES = {
    "src/evaluation_kg/campaign_freeze.py",
    "analises/campanha-gemini-20261126/orcamento.py",
    "analises/refinamento-pipeline-30-obras-20261128/executar_independente.py",
}
FULL_CAMPAIGN_OPERATION = {
    "batch_sizes": MODEL_BATCH_SIZES | {"nano": 20},
    "model_workers": MODEL_WORKERS | {"nano": 16},
    "retry_generation_rounds": True,
}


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
        "diagnostic_profile": APPROVED_PROFILE,
        "full_campaign_operation": FULL_CAMPAIGN_OPERATION,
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


def pilot_validator_transition(work, frozen, observed, revision):
    freeze_path = work / "configuracao-nova.json"
    scope_path = work / "escopo-atual.json"
    scope = read_json(scope_path)
    frozen_hash = digest_file(freeze_path)
    campaign = frozen["campaign_id"]
    if (scope.get("controlled_batch") is not True or scope.get("campaign_id") != campaign
            or set(scope.get("service_ids", [])) != PILOT_SERVICES or scope.get("planned_results") != 160
            or scope.get("conditions") != 80 or scope.get("frozen_sha256") != frozen_hash):
        raise ValueError("A revisão do validador exige o escopo original do piloto")
    before = frozen["implementation"]
    after = observed["implementation"]
    changed = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}
    if (changed != PILOT_VALIDATOR_FILES or before.keys() != after.keys()
            or frozen != observed | {"implementation": before, "campaign_id": campaign}):
        raise ValueError("A revisão do validador alteraria a configuração ou o código funcional congelado")

    root = Path(__file__).resolve().parents[2]
    if not isinstance(revision, str) or len(revision) != 40 or any(c not in "0123456789abcdef" for c in revision):
        raise ValueError("Informe a revisão aprovada do validador como SHA Git completo")
    if subprocess.run(["git", "merge-base", "--is-ancestor", PILOT_VALIDATOR_BASE, revision],
                      cwd=root, capture_output=True).returncode:
        raise ValueError("A revisão do validador deve descender da revisão executada no piloto")
    for commit, expected in ((PILOT_VALIDATOR_BASE, before), (revision, after)):
        for name in sorted(changed):
            blob = subprocess.check_output(["git", "show", f"{commit}:{name}"], cwd=root)
            if sha256(blob).hexdigest() != expected[name]:
                raise ValueError(f"SHA-256 divergente da revisão {commit}: {name}")
    return {
        "format": "costlink-pilot-validator-revision-v1",
        "campaign_id": campaign,
        "frozen_sha256": frozen_hash,
        "scope_sha256": digest_file(scope_path),
        "original_commit": PILOT_VALIDATOR_BASE,
        "validator_commit": revision,
        "implementation_changes": {name: {"original": before[name], "validator": after[name]}
                                   for name in sorted(changed)},
    }


def record_pilot_validator_revision(work, backup, fixture, revision):
    """Bind the reviewed validation-only commit without changing the original freeze."""
    import fcntl

    if work.resolve() == backup.resolve():
        raise ValueError("O congelamento deve ser conferido com uma restauração separada")
    with (work / "campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name in ("configuracao-nova.json", "escopo-atual.json"):
            if digest_file(work / name) != digest_file(backup / name):
                raise ValueError(f"Documento original divergente do backup: {name}")
        frozen = read_json(work / "configuracao-nova.json")
        root = Path(__file__).resolve().parents[2]
        observed = frozen_manifest(root, fixture) | {"observed_graph": frozen["observed_graph"]}
        receipt = pilot_validator_transition(work, frozen, observed, revision)
        path = work / PILOT_VALIDATOR_RECORD
        if path.exists():
            if read_json(path) != receipt:
                raise ValueError("Já existe outro registro de revisão do validador")
        else:
            atomic_json(path, receipt)
        return receipt


def generation_retry_transition(work, frozen, observed, revision, *, require_head=True):
    scope_path = work / "escopo-atual.json"
    scope = read_json(scope_path)
    frozen_hash = digest_file(work / "configuracao-nova.json")
    campaign = frozen["campaign_id"]
    if (scope.get("controlled_batch") is not False or scope.get("campaign_id") != campaign
            or scope.get("service_ids") != frozen["corpus"]["service_ids"]
            or scope.get("planned_results") != 68960 or scope.get("conditions") != 80
            or scope.get("frozen_sha256") != frozen_hash):
        raise ValueError("A revisão da retentativa exige o escopo integral original")
    before = frozen["implementation"]
    after = observed["implementation"]
    changed = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}
    if (changed != GENERATION_RETRY_FILES or before.keys() != after.keys()
            or frozen != observed | {"implementation": before, "campaign_id": campaign}):
        raise ValueError("Revisão da retentativa alteraria a configuração experimental congelada")

    root = Path(__file__).resolve().parents[2]
    if (not isinstance(revision, str) or len(revision) != 40
            or any(c not in "0123456789abcdef" for c in revision)):
        raise ValueError("Informe o SHA completo da revisão aprovada da retentativa")
    if require_head and subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() != revision:
        raise ValueError("Checkout diferente da revisão aprovada da retentativa")
    if subprocess.run(["git", "merge-base", "--is-ancestor", GENERATION_RETRY_BASE, revision],
                      cwd=root, capture_output=True).returncode:
        raise ValueError("A revisão deve descender da implementação original da campanha")
    for commit, expected in ((GENERATION_RETRY_BASE, before), (revision, after)):
        for name in sorted(changed):
            blob = subprocess.check_output(["git", "show", f"{commit}:{name}"], cwd=root)
            if sha256(blob).hexdigest() != expected[name]:
                raise ValueError(f"SHA-256 divergente da revisão {commit}: {name}")
    return {
        "format": "costlink-generation-retry-revision-v1",
        "campaign_id": campaign,
        "frozen_sha256": frozen_hash,
        "scope_sha256": digest_file(scope_path),
        "original_commit": GENERATION_RETRY_BASE,
        "retry_commit": revision,
        "policy": {"model_key": "inkling-2-mini", "failure": "generation_limit",
                   "attempts_per_round": 4, "requeue_pending": True},
        "implementation_changes": {name: {"original": before[name], "revised": after[name]}
                                   for name in sorted(changed)},
    }


def qdrant_validator_transition(work, frozen, observed, revision, *, require_head=True):
    retry_path = work / GENERATION_RETRY_RECORD
    retry = read_json(retry_path)
    if retry["retry_commit"] != QDRANT_VALIDATOR_BASE:
        raise ValueError("A revisão do Qdrant exige o registro original das rodadas")
    prior = frozen["implementation"] | {
        name: change["revised"] for name, change in retry["implementation_changes"].items()
    }
    if retry != generation_retry_transition(work, frozen, observed | {"implementation": prior},
                                           QDRANT_VALIDATOR_BASE, require_head=False):
        raise ValueError("Registro anterior das rodadas divergente")
    after = observed["implementation"]
    changed = {name for name in prior.keys() | after.keys() if prior.get(name) != after.get(name)}
    if changed != CAMPAIGN_RESUME_FILES or prior.keys() != after.keys():
        raise ValueError("A revisão do Qdrant alteraria a implementação experimental")
    root = Path(__file__).resolve().parents[2]
    if require_head and subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() != revision:
        raise ValueError("Checkout diferente da revisão aprovada do Qdrant")
    if subprocess.run(["git", "merge-base", "--is-ancestor", QDRANT_VALIDATOR_BASE, revision],
                      cwd=root, capture_output=True).returncode:
        raise ValueError("A revisão do Qdrant deve descender da versão com rodadas")
    for commit, expected in ((QDRANT_VALIDATOR_BASE, prior), (revision, after)):
        for name in sorted(changed):
            blob = subprocess.check_output(["git", "show", f"{commit}:{name}"], cwd=root)
            if sha256(blob).hexdigest() != expected[name]:
                raise ValueError(f"SHA-256 divergente da revisão {commit}: {name}")
    return {
        "format": "costlink-qdrant-validator-revision-v1",
        "campaign_id": frozen["campaign_id"],
        "frozen_sha256": retry["frozen_sha256"],
        "scope_sha256": retry["scope_sha256"],
        "retry_record_sha256": digest_file(retry_path),
        "retry_commit": QDRANT_VALIDATOR_BASE,
        "validator_commit": revision,
        "retry_models": sorted(frozen["settings"]["modelos"]),
        "implementation_changes": {name: {"original": prior[name], "revised": after[name]} for name in sorted(changed)},
    }


def record_generation_retry_revision(work, backup, fixture, revision, *, qdrant_validator=False):
    import fcntl

    if work.resolve() == backup.resolve():
        raise ValueError("A revisão deve ser confrontada com uma restauração separada")
    with (work / "campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        names = ["configuracao-nova.json", "escopo-atual.json"]
        if qdrant_validator:
            names.append(GENERATION_RETRY_RECORD)
        for name in names:
            if digest_file(work / name) != digest_file(backup / name):
                raise ValueError(f"Documento original divergente do backup: {name}")
        frozen = read_json(work / "configuracao-nova.json")
        root = Path(__file__).resolve().parents[2]
        observed = frozen_manifest(root, fixture) | {"observed_graph": frozen["observed_graph"]}
        if qdrant_validator:
            receipt = qdrant_validator_transition(work, frozen, observed, revision)
            path = work / QDRANT_VALIDATOR_RECORD
        else:
            receipt = generation_retry_transition(work, frozen, observed, revision)
            path = work / GENERATION_RETRY_RECORD
        if path.exists():
            if read_json(path) != receipt:
                raise ValueError("Já existe outro registro de revisão da retentativa")
        else:
            atomic_json(path, receipt)
        return receipt


def parallelism_transition(work, frozen, observed, revision, qwen_legacy_until, *, require_head=True):
    previous_path = work / QDRANT_VALIDATOR_RECORD
    previous = read_json(previous_path)
    if previous["validator_commit"] != PARALLELISM_BASE:
        raise ValueError("Revisão de origem do paralelismo divergente")
    before = frozen["implementation"] | {
        name: pair["revised"] for name, pair in previous["implementation_changes"].items()
    }
    prior_observed = observed | {"implementation": before}
    if previous != qdrant_validator_transition(work, frozen, prior_observed, PARALLELISM_BASE,
                                               require_head=False):
        raise ValueError("Registro anterior de retomada divergente")
    scope = read_json(work / "escopo-atual.json")
    if (scope.get("workers_per_model") != 1 or scope.get("parallel_models") is not True
            or type(qwen_legacy_until) is not int or qwen_legacy_until % 16
            or not 0 <= qwen_legacy_until <= frozen["corpus"]["services"]):
        raise ValueError("Limites operacionais ou prefixo de lotes divergentes")

    after = observed["implementation"]
    changed = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}
    allowed = {"src/evaluation_kg/campaign_freeze.py",
               "analises/refinamento-pipeline-30-obras-20261128/executar_independente.py"}
    if changed != allowed or before.keys() != after.keys():
        raise ValueError("A revisão alteraria arquivos fora do controle de execução")
    root = Path(__file__).resolve().parents[2]
    if require_head and subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() != revision:
        raise ValueError("Checkout diferente da revisão autorizada de paralelismo")
    if subprocess.run(["git", "merge-base", "--is-ancestor", PARALLELISM_BASE, revision],
                      cwd=root, capture_output=True).returncode:
        raise ValueError("Revisão de paralelismo fora do histórico verificado")
    for commit, expected in ((PARALLELISM_BASE, before), (revision, after)):
        for name in sorted(changed):
            blob = subprocess.check_output(["git", "show", f"{commit}:{name}"], cwd=root)
            if sha256(blob).hexdigest() != expected[name]:
                raise ValueError(f"SHA-256 divergente da revisão {commit}: {name}")
    return {
        "format": "costlink-campaign-parallelism-v1", "campaign_id": frozen["campaign_id"],
        "scope_sha256": previous["scope_sha256"], "frozen_sha256": previous["frozen_sha256"],
        "previous_revision_sha256": digest_file(previous_path), "previous_commit": PARALLELISM_BASE,
        "executor_commit": revision, "workers_per_model": 12,
        "batch_sizes": {"gemini": 16, "nano": 16, "inkling": 16, "qwen": 30},
        "qwen_legacy_until": qwen_legacy_until,
        "implementation_changes": {name: {"original": before[name], "revised": after[name]}
                                   for name in sorted(changed)},
    }


def record_parallelism_revision(work, backup, fixture, revision):
    import fcntl

    if work.resolve() == backup.resolve():
        raise ValueError("O paralelismo deve ser conferido com uma restauração separada")
    with (work / "campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name in ("configuracao-nova.json", "escopo-atual.json", GENERATION_RETRY_RECORD, QDRANT_VALIDATOR_RECORD):
            if digest_file(work / name) != digest_file(backup / name):
                raise ValueError(f"Documento original divergente do backup: {name}")
        frozen = read_json(work / "configuracao-nova.json")
        root = Path(__file__).resolve().parents[2]
        observed = frozen_manifest(root, fixture) | {"observed_graph": frozen["observed_graph"]}
        path = work / PARALLELISM_RECORD
        if path.exists():
            old = read_json(path)
            receipt = parallelism_transition(work, frozen, observed, revision, old["qwen_legacy_until"])
            if old != receipt:
                raise ValueError("Já existe outro registro de paralelismo")
            return receipt
        completed = []
        for marker in sorted((work / "qwen" / "lotes").glob("*.json")):
            lot = read_json(marker)
            if (lot["modelo"] == "qwen" and lot["fim"] % 16 == 0 and lot["fim"] - lot["inicio"] == 15
                    and lot["contagens"] == {"success": 320}):
                completed.append(lot["fim"])
        receipt = parallelism_transition(work, frozen, observed, revision, max(completed, default=0))
        atomic_json(path, receipt)
        return receipt


def capacity_implementation_changes(before, after, allowed, base, revision, *, require_head=True):
    changed = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}
    if changed != set(allowed) or after.keys() != before.keys():
        raise ValueError("A revisão alteraria arquivos fora do controle de execução")
    root = Path(__file__).resolve().parents[2]
    if (require_head and subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() != revision
            or subprocess.run(["git", "merge-base", "--is-ancestor", base, revision],
                              cwd=root, capture_output=True).returncode):
        raise ValueError("Revisão de capacidade fora do histórico verificado")
    for commit, expected in ((base, before), (revision, after)):
        for name in sorted(changed):
            blob = subprocess.check_output(["git", "show", f"{commit}:{name}"], cwd=root)
            if sha256(blob).hexdigest() != expected[name]:
                raise ValueError(f"SHA-256 divergente da revisão {commit}: {name}")
    return {name: {"original": before[name], "revised": after[name]} for name in sorted(changed)}


def model_capacity_transition(work, frozen, observed, revision, legacy_until, *, require_head=True):
    previous_path = work / PARALLELISM_RECORD
    previous = read_json(previous_path)
    if previous["executor_commit"] != MODEL_CAPACITY_BASE:
        raise ValueError("Revisão de origem da capacidade divergente")
    before = frozen["implementation"].copy()
    for source in (read_json(work / QDRANT_VALIDATOR_RECORD), previous):
        before.update({name: change["revised"] for name, change in source["implementation_changes"].items()})
    if previous != parallelism_transition(
            work, frozen, observed | {"implementation": before},
            MODEL_CAPACITY_BASE, previous["qwen_legacy_until"], require_head=False):
        raise ValueError("Paralelismo anterior divergente")
    if (set(legacy_until) != set(MODEL_WORKERS)
            or legacy_until["qwen"] != previous["qwen_legacy_until"] or legacy_until["nano"] != 0
            or any(type(end) is not int or end % 16 or not 0 <= end <= frozen["corpus"]["services"]
                   for end in legacy_until.values())):
        raise ValueError("Limites dos lotes anteriores divergentes")
    changes = capacity_implementation_changes(before, observed["implementation"], previous["implementation_changes"],
                                              MODEL_CAPACITY_BASE, revision, require_head=require_head)
    return {
        "format": "costlink-campaign-model-capacity-v1", "campaign_id": frozen["campaign_id"],
        "scope_sha256": previous["scope_sha256"], "frozen_sha256": previous["frozen_sha256"],
        "previous_revision_sha256": digest_file(previous_path), "previous_commit": MODEL_CAPACITY_BASE,
        "executor_commit": revision, "workers_per_model": previous["workers_per_model"],
        "model_workers": MODEL_WORKERS, "batch_sizes": MODEL_BATCH_SIZES, "legacy_until": legacy_until,
        "implementation_changes": changes,
    }


def record_model_capacity(work, backup, fixture, revision):
    import fcntl

    if work.resolve() == backup.resolve():
        raise ValueError("A capacidade deve ser conferida com uma restauração separada")
    with (work / "campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name in ("configuracao-nova.json", "escopo-atual.json", GENERATION_RETRY_RECORD,
                     QDRANT_VALIDATOR_RECORD, PARALLELISM_RECORD):
            if digest_file(work / name) != digest_file(backup / name):
                raise ValueError(f"Documento original divergente do backup: {name}")
        frozen = read_json(work / "configuracao-nova.json")
        root = Path(__file__).resolve().parents[2]
        observed = frozen_manifest(root, fixture) | {"observed_graph": frozen["observed_graph"]}
        path = work / MODEL_CAPACITY_RECORD
        if path.exists():
            old = read_json(path)
            record = model_capacity_transition(work, frozen, observed, revision, old["legacy_until"])
            if old != record:
                raise ValueError("Já existe outro registro de capacidade")
            return record
        previous = read_json(work / PARALLELISM_RECORD)
        legacy_until = {name: 0 for name in MODEL_WORKERS}
        legacy_until["qwen"] = previous["qwen_legacy_until"]
        for model in ("gemini", "inkling"):
            for folder in ("lotes", "lotes-revalidados"):
                for marker in (work / model / folder).glob("*.json"):
                    lot = read_json(marker)
                    if (lot["modelo"] == model and lot["fim"] % 16 == 0 and lot["fim"] - lot["inicio"] == 15
                            and lot["contagens"] == {"success": 320}):
                        legacy_until[model] = max(legacy_until[model], lot["fim"])
        record = model_capacity_transition(work, frozen, observed, revision, legacy_until)
        atomic_json(path, record)
        return record


def nano_capacity_transition(work, frozen, observed, revision, cutoff):
    previous_path = work / MODEL_CAPACITY_RECORD
    previous = read_json(previous_path)
    if previous["executor_commit"] != NANO_CAPACITY_BASE:
        raise ValueError("Revisão de origem da capacidade do Nano divergente")
    before = observed["implementation"] | {
        name: change["revised"] for name, change in previous["implementation_changes"].items()
    }
    if previous != model_capacity_transition(
            work, frozen, observed | {"implementation": before}, NANO_CAPACITY_BASE,
            previous["legacy_until"], require_head=False):
        raise ValueError("Capacidade anterior divergente")
    if type(cutoff) is not int or cutoff % 16 or not 0 <= cutoff <= frozen["corpus"]["services"]:
        raise ValueError("Limite dos lotes anteriores do Nano divergente")
    changes = capacity_implementation_changes(before, observed["implementation"], previous["implementation_changes"],
                                              NANO_CAPACITY_BASE, revision)
    return previous | {
        "format": "costlink-campaign-nano-capacity-v1", "previous_revision_sha256": digest_file(previous_path),
        "previous_commit": NANO_CAPACITY_BASE, "executor_commit": revision,
        "model_workers": previous["model_workers"] | {"nano": 16},
        "batch_sizes": previous["batch_sizes"] | {"nano": 20},
        "legacy_until": previous["legacy_until"] | {"nano": cutoff},
        "implementation_changes": changes,
    }


def record_nano_capacity(work, backup, fixture, revision):
    import fcntl

    if work.resolve() == backup.resolve():
        raise ValueError("A capacidade deve ser conferida com uma restauração separada")
    with (work / "campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name in ("configuracao-nova.json", "escopo-atual.json", GENERATION_RETRY_RECORD,
                     QDRANT_VALIDATOR_RECORD, PARALLELISM_RECORD, MODEL_CAPACITY_RECORD):
            if digest_file(work / name) != digest_file(backup / name):
                raise ValueError(f"Documento original divergente do backup: {name}")
        frozen = read_json(work / "configuracao-nova.json")
        root = Path(__file__).resolve().parents[2]
        observed = frozen_manifest(root, fixture) | {"observed_graph": frozen["observed_graph"]}
        path = work / NANO_CAPACITY_RECORD
        if path.exists():
            old = read_json(path)
            if old != nano_capacity_transition(work, frozen, observed, revision, old["legacy_until"]["nano"]):
                raise ValueError("Já existe outro registro de capacidade do Nano")
            return old
        cutoff = 0
        for folder in ("lotes", "lotes-revalidados"):
            for marker in (work / "nano" / folder).glob("*.json"):
                lot = read_json(marker)
                if (lot["modelo"] == "nano" and lot["fim"] % 16 == 0 and lot["fim"] - lot["inicio"] == 15
                        and lot["contagens"] == {"success": 320}):
                    cutoff = max(cutoff, lot["fim"])
        record = nano_capacity_transition(work, frozen, observed, revision, cutoff)
        atomic_json(path, record)
        return record


def credit_refresh_revision(work, frozen, observed, revision, *, require_head=True):
    scope_path = work / "escopo-atual.json"
    scope = read_json(scope_path)
    frozen_sha = digest_file(work / "configuracao-nova.json")
    if (scope["controlled_batch"] is not False or scope["campaign_id"] != frozen["campaign_id"]
            or scope["frozen_sha256"] != frozen_sha or not scope["parallel_models"]
            or scope["planned_results"] != 68960 or scope["conditions"] != 80
            or observed | {"implementation": frozen["implementation"], "campaign_id": frozen["campaign_id"]} != frozen):
        raise ValueError("A revisão de recarga exige o mesmo congelamento e escopo da campanha integral")
    changes = capacity_implementation_changes(frozen["implementation"], observed["implementation"],
                                              CREDIT_REFRESH_FILES, CREDIT_REFRESH_BASE, revision, require_head=require_head)
    return {"format": "costlink-campaign-credit-refresh-v1", "campaign_id": frozen["campaign_id"],
            "frozen_sha256": frozen_sha, "scope_sha256": digest_file(scope_path),
            "previous_commit": CREDIT_REFRESH_BASE, "executor_commit": revision,
            "implementation_changes": changes}


def lost_response_revision(work, frozen, observed, revision, *, require_head=True):
    credit_path = work / CREDIT_REFRESH_RECORD
    credit = read_json(credit_path)
    before = frozen["implementation"] | {name: change["revised"] for name, change in credit["implementation_changes"].items()}
    if credit != credit_refresh_revision(work, frozen, observed | {"implementation": before},
                                         LOST_RESPONSE_BASE, require_head=False):
        raise ValueError("Registro anterior da recarga divergente")
    changes = capacity_implementation_changes(before, observed["implementation"], LOST_RESPONSE_FILES,
                                              LOST_RESPONSE_BASE, revision, require_head=require_head)
    return {"format": "costlink-campaign-lost-response-retry-v1", "campaign_id": frozen["campaign_id"],
            "frozen_sha256": credit["frozen_sha256"], "scope_sha256": credit["scope_sha256"],
            "previous_revision_sha256": digest_file(credit_path), "previous_commit": LOST_RESPONSE_BASE,
            "executor_commit": revision, "implementation_changes": changes}


def provider_block_revision(work, frozen, observed, revision, *, require_head=True):
    previous_path = work / LOST_RESPONSE_RECORD
    previous = read_json(previous_path)
    credit = read_json(work / CREDIT_REFRESH_RECORD)
    before = frozen["implementation"] | {
        name: change["revised"] for record in (credit, previous)
        for name, change in record["implementation_changes"].items()
    }
    if previous != lost_response_revision(work, frozen, observed | {"implementation": before},
                                          PROVIDER_BLOCK_BASE, require_head=False):
        raise ValueError("Registro anterior da retentativa divergente")
    changes = capacity_implementation_changes(before, observed["implementation"], PROVIDER_BLOCK_FILES,
                                              PROVIDER_BLOCK_BASE, revision, require_head=require_head)
    return {"format": "costlink-campaign-provider-block-v1", "campaign_id": frozen["campaign_id"],
            "frozen_sha256": previous["frozen_sha256"], "scope_sha256": previous["scope_sha256"],
            "previous_revision_sha256": digest_file(previous_path), "previous_commit": PROVIDER_BLOCK_BASE,
            "executor_commit": revision, "implementation_changes": changes}


def balance_retry_revision(work, frozen, observed, revision, *, require_head=True):
    previous_path = work / PROVIDER_BLOCK_RECORD
    previous = read_json(previous_path)
    earlier = (read_json(work / CREDIT_REFRESH_RECORD), read_json(work / LOST_RESPONSE_RECORD), previous)
    before = frozen["implementation"] | {
        name: change["revised"] for record in earlier for name, change in record["implementation_changes"].items()
    }
    if previous != provider_block_revision(work, frozen, observed | {"implementation": before},
                                           BALANCE_RETRY_BASE, require_head=False):
        raise ValueError("Registro anterior do bloqueio do provedor divergente")
    changes = capacity_implementation_changes(before, observed["implementation"], BALANCE_RETRY_FILES,
                                              BALANCE_RETRY_BASE, revision, require_head=require_head)
    return {"format": "costlink-campaign-balance-retry-v1", "campaign_id": frozen["campaign_id"],
            "frozen_sha256": previous["frozen_sha256"], "scope_sha256": previous["scope_sha256"],
            "previous_revision_sha256": digest_file(previous_path), "previous_commit": BALANCE_RETRY_BASE,
            "executor_commit": revision, "implementation_changes": changes}


def storage_margin_revision(work, frozen, observed, revision):
    previous_path = work / BALANCE_RETRY_RECORD
    previous = read_json(previous_path)
    prior_records = [read_json(work / name) for name in (CREDIT_REFRESH_RECORD, LOST_RESPONSE_RECORD,
                                                         PROVIDER_BLOCK_RECORD)] + [previous]
    before = frozen["implementation"] | {
        name: change["revised"] for record in prior_records for name, change in record["implementation_changes"].items()
    }
    if read_json(work / "escopo-atual.json").get("storage_volume") != "/mnt/c":
        raise ValueError("A margem revisada se aplica ao volume C: desta campanha")
    if previous != balance_retry_revision(work, frozen, observed | {"implementation": before},
                                          STORAGE_MARGIN_BASE, require_head=False):
        raise ValueError("Registro anterior da retentativa por saldo divergente")
    changes = capacity_implementation_changes(before, observed["implementation"], STORAGE_MARGIN_FILES,
                                              STORAGE_MARGIN_BASE, revision)
    return {"format": "costlink-campaign-storage-margin-v1", "campaign_id": frozen["campaign_id"],
            "frozen_sha256": previous["frozen_sha256"], "scope_sha256": previous["scope_sha256"],
            "previous_revision_sha256": digest_file(previous_path), "previous_commit": STORAGE_MARGIN_BASE,
            "executor_commit": revision, "implementation_changes": changes,
            "storage_volume": "/mnt/c", "minimum_free_bytes": STORAGE_MARGIN_BYTES}


def freeze_execution(work, manifest, graph, index, collection, *, enable_credit_refresh=False,
                     enable_lost_response_retry=False, enable_provider_block=False, enable_balance_retry=False,
                     enable_storage_margin=False):
    validate_infrastructure(graph, index, manifest, collection)
    stamp_path = work / "configuracao-nova.json"
    observed = manifest | {"observed_graph": graph}
    if stamp_path.exists():
        old = read_json(stamp_path)
        transition_path = work / PILOT_VALIDATOR_RECORD
        retry_path = work / GENERATION_RETRY_RECORD
        qdrant_path = work / QDRANT_VALIDATOR_RECORD
        parallelism_path = work / PARALLELISM_RECORD
        capacity_path = work / MODEL_CAPACITY_RECORD
        nano_path = work / NANO_CAPACITY_RECORD
        credit_path = work / CREDIT_REFRESH_RECORD
        lost_path = work / LOST_RESPONSE_RECORD
        provider_path = work / PROVIDER_BLOCK_RECORD
        balance_path = work / BALANCE_RETRY_RECORD
        margin_path = work / STORAGE_MARGIN_RECORD
        if margin_path.exists() or enable_storage_margin:
            if not balance_path.exists() or any(path.exists() for path in (transition_path, retry_path, qdrant_path,
                                                                             parallelism_path, capacity_path, nano_path)):
                raise ValueError("A revisão de disco requer o registro da retentativa por saldo")
            root = Path(__file__).resolve().parents[2]
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
            expected = storage_margin_revision(work, old, observed, revision)
            if not margin_path.exists():
                atomic_json(margin_path, expected)
            elif read_json(margin_path) != expected:
                raise ValueError("Registro da revisão de disco divergente")
        elif balance_path.exists() or enable_balance_retry:
            if not provider_path.exists() or any(path.exists() for path in (transition_path, retry_path, qdrant_path,
                                                                              parallelism_path, capacity_path, nano_path)):
                raise ValueError("A revisão de saldo requer o registro do bloqueio do provedor")
            root = Path(__file__).resolve().parents[2]
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
            expected = balance_retry_revision(work, old, observed, revision)
            if not balance_path.exists():
                atomic_json(balance_path, expected)
            elif read_json(balance_path) != expected:
                raise ValueError("Registro da revisão de saldo divergente")
        elif provider_path.exists() or enable_provider_block:
            if not lost_path.exists() or any(path.exists() for path in (transition_path, retry_path, qdrant_path,
                                                                          parallelism_path, capacity_path, nano_path)):
                raise ValueError("A revisão do provedor requer o registro da retentativa de transporte")
            root = Path(__file__).resolve().parents[2]
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
            expected = provider_block_revision(work, old, observed, revision)
            if not provider_path.exists():
                atomic_json(provider_path, expected)
            elif read_json(provider_path) != expected:
                raise ValueError("Registro de revisão do provedor divergente")
        elif lost_path.exists() or enable_lost_response_retry:
            if not credit_path.exists() or any(path.exists() for path in (transition_path, retry_path, qdrant_path,
                                                                           parallelism_path, capacity_path, nano_path)):
                raise ValueError("Retentativa de transporte requer a revisão de recarga da campanha integral")
            root = Path(__file__).resolve().parents[2]
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
            expected = lost_response_revision(work, old, observed, revision)
            if not lost_path.exists():
                atomic_json(lost_path, expected)
            elif read_json(lost_path) != expected:
                raise ValueError("Registro de revisão da retentativa divergente")
        elif credit_path.exists() or enable_credit_refresh:
            if any(path.exists() for path in (transition_path, retry_path, qdrant_path, parallelism_path,
                                              capacity_path, nano_path)):
                raise ValueError("A revisão de recarga exige a configuração original desta campanha integral")
            root = Path(__file__).resolve().parents[2]
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
            expected = credit_refresh_revision(work, old, observed, revision)
            if not credit_path.exists():
                atomic_json(credit_path, expected)
            elif read_json(credit_path) != expected:
                raise ValueError("Registro de revisão de recarga divergente")
        elif nano_path.exists():
            recorded = read_json(nano_path)
            if (transition_path.exists() or not retry_path.exists() or not qdrant_path.exists()
                    or not parallelism_path.exists() or not capacity_path.exists()
                    or recorded != nano_capacity_transition(work, old, observed, recorded["executor_commit"],
                                                             recorded["legacy_until"]["nano"])):
                raise ValueError("Registro da capacidade do Nano divergente")
        elif capacity_path.exists():
            recorded = read_json(capacity_path)
            if (transition_path.exists() or not retry_path.exists() or not qdrant_path.exists()
                    or not parallelism_path.exists()
                    or recorded != model_capacity_transition(work, old, observed, recorded["executor_commit"],
                                                              recorded["legacy_until"])):
                raise ValueError("Registro da capacidade por modelo divergente")
        elif parallelism_path.exists():
            recorded = read_json(parallelism_path)
            if (transition_path.exists() or not retry_path.exists() or not qdrant_path.exists()
                    or recorded != parallelism_transition(work, old, observed, recorded["executor_commit"],
                                                         recorded["qwen_legacy_until"])):
                raise ValueError("Registro de revisão do paralelismo divergente")
        elif qdrant_path.exists():
            recorded = read_json(qdrant_path)
            if (transition_path.exists() or not retry_path.exists()
                    or recorded != qdrant_validator_transition(work, old, observed, recorded["validator_commit"])):
                raise ValueError("Registro de revisão do Qdrant divergente")
        elif retry_path.exists():
            recorded = read_json(retry_path)
            if (transition_path.exists()
                    or recorded != generation_retry_transition(work, old, observed, recorded["retry_commit"])):
                raise ValueError("Registro de revisão da retentativa divergente")
        elif old.get("campaign_id") and transition_path.exists():
            recorded = read_json(transition_path)
            if recorded != pilot_validator_transition(work, old, observed, recorded["validator_commit"]):
                raise ValueError("Registro de revisão do validador divergente")
        elif not old.get("campaign_id") or old != observed | {"campaign_id": old["campaign_id"]}:
            raise ValueError("A campanha existente tem outra configuração ou identidade")
        return old
    if (enable_credit_refresh or enable_lost_response_retry or enable_provider_block or enable_balance_retry
            or enable_storage_margin
            or {path.name for path in work.iterdir()} - {"campaign.lock", "retrieval-audit"}):
        raise ValueError("A nova campanha requer um diretório próprio vazio")
    observed["campaign_id"] = uuid4().hex
    atomic_json(stamp_path, observed)
    return observed


if __name__ == "__main__":
    from argparse import ArgumentParser

    parser = ArgumentParser(description="Registra uma revisão autorizada sem reescrever o congelamento.")
    parser.add_argument("work", type=Path)
    parser.add_argument("backup", type=Path)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("revision")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--generation-retry", action="store_true")
    mode.add_argument("--qdrant-validator", action="store_true")
    mode.add_argument("--parallelism", action="store_true")
    mode.add_argument("--model-capacity", action="store_true")
    mode.add_argument("--nano-capacity", action="store_true")
    args = parser.parse_args()
    if args.nano_capacity:
        result = record_nano_capacity(args.work, args.backup, args.fixture, args.revision)
    elif args.model_capacity:
        result = record_model_capacity(args.work, args.backup, args.fixture, args.revision)
    elif args.parallelism:
        result = record_parallelism_revision(args.work, args.backup, args.fixture, args.revision)
    elif args.generation_retry or args.qdrant_validator:
        result = record_generation_retry_revision(args.work, args.backup, args.fixture, args.revision,
                                                  qdrant_validator=args.qdrant_validator)
    else:
        result = record_pilot_validator_revision(args.work, args.backup, args.fixture, args.revision)
    print(json.dumps(result))
