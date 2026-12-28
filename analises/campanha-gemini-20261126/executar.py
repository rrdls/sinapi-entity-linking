"""Run the final Gemini comparison using the native benchmark runners."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from copy import deepcopy
from functools import lru_cache
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import sys
from threading import Event, Lock, Semaphore, local
from time import perf_counter, sleep
from unittest.mock import patch

import httpx

from chain_kg import benchmark_runner as chain, pipeline
from chain_kg.graphdb_store import DEFAULT_CHAIN_KG_QUERY_ENDPOINT as ENDPOINT, GraphDBKGStore
from config import models
from evaluation_kg.benchmark_artifacts import atomic_bytes, atomic_json

from semantic_baseline import benchmark_runner as baseline
from semantic_baseline.pipeline import _candidate_from_document, _class_filter_options
from sinapi.qdrant_simple import QdrantSinapi
from requests.exceptions import ConnectionError, Timeout

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / "dados-locais/campanha-gemini-20261126"
RETRIEVAL_AUDIT_DIR = None
sys.path.insert(0, str(ROOT / "analises/selecao-classe-sinapi-20261124"))
from src.retrieval_audit import ACTIVE as RETRIEVAL_AUDIT, audit_run, audit_scope, json_bytes
from rodar_gemini_eniac import CachedTransport, cache_catalog_prefix

MODEL = "gemini-3.1-flash-lite"
K = [5, 10, 15, 20, 25]
CLASSES = "PARE PISO REVE PINT ESQV IMPE COBE PAVI DROP INHI INEL".split()
INPUT = ROOT / "dados-locais/pos-diagnostico-20261126/integral-entradas-revisadas.json"
PROJECT = "30-obras"
MODES = ("hybrid", "dense", "sparse")
EXPERIMENTS = {arm: {k: f"gemini-medium-final-{arm}-k{k}" for k in K}
               for arm in ("chain-kg", *MODES)}
RATES = {"prompt": .125, "completion": .75}
chain.RESULTS_DIR = WORK / "results"
chain.TRACES_DIR = WORK / "traces"
STATE = local()
STOP = Event()
LOCK = Lock()
CACHE_LOCKS = {}
WARM_UNTIL = {}


def read(path):
    return json.loads(path.read_text())


class Budget:
    def __init__(self, cap):
        self.cap = cap
        self.spent = sum(entry["charged_usd"] for path in WORK.glob("http/*/*-receipt.json")
                         for entry in [read(path)])
        self.spent += sum(read(path)["bound"] for path in WORK.glob("http/*/*-reservation.json")
                          if not path.with_name(path.name.replace("-reservation", "-receipt")).exists())
        self.inflight = 0.0

    def reserve(self, bound):
        with LOCK:
            if STOP.is_set():
                raise RuntimeError("Campanha interrompida")
            if self.spent + bound > self.cap:
                STOP.set()
                raise RuntimeError("Teto de gasto atingido")
            if self.spent + self.inflight + bound > self.cap:
                return False
            self.inflight += bound
            return True

    def settle(self, bound, charged):
        with LOCK:
            self.inflight -= bound
            self.spent += charged


class Capture(CachedTransport):
    def __init__(self, folder, budget, reuse_identical=False):
        super().__init__(CACHE_LOCKS, WARM_UNTIL)
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.budget = budget
        self.reuse_identical = reuse_identical
        self.tail = max((int(path.name.split("-", 1)[0]) for path in folder.glob("*-*.json")
                         if path.name.split("-", 1)[0].isdigit()), default=0)
        self.replay = {}
        for path in sorted(folder.glob("*-receipt.json")):
            item = read(path)
            if item["finish"] == ["stop"] and item["http"] == 200:
                self.replay.setdefault(item["hash"], []).append(path.with_name(path.name.replace("-receipt", "-response")))

    def handle_request(self, request):
        body = json.loads(request.content)
        assert body["model"] == "google/gemini-3.1-flash-lite"
        assert body["max_tokens"] == 8192 and body["reasoning"] == {"effort": "medium"}
        assert body["service_tier"] == "flex" and body["temperature"] == 0
        body["provider"]["max_price"] = RATES
        body["usage"] = {"include": True}
        cache_catalog_prefix(body)
        digest = sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if self.replay.get(digest):
            path = self.replay[digest][0] if self.reuse_identical else self.replay[digest].pop(0)
            return httpx.Response(200, json=read(path))
        headers = {name: value for name, value in request.headers.items() if name != "content-length"}
        request = httpx.Request(request.method, request.url, headers=headers, json=body, extensions=request.extensions)
        bound = ((len(request.content) + 4096) * RATES["prompt"] + body["max_tokens"] * RATES["completion"]) / 1e6
        while not self.budget.reserve(bound):
            sleep(.25)
        self.tail += 1
        prefix = f"{self.tail:04d}"
        stage = body["response_format"]["json_schema"]["name"]
        atomic_json(self.folder / f"{prefix}-request.json", body)
        atomic_json(self.folder / f"{prefix}-reservation.json", {"bound": bound, "hash": digest, "stage": stage})
        charged = bound
        try:
            response = super().handle_request(request)
            response.read()
            try:
                payload = response.json()
            except ValueError:
                payload = {"non_json": response.text}
            atomic_json(self.folder / f"{prefix}-response.json", payload)
            usage = payload.get("usage") or {}
            cost = usage.get("cost")
            charged = cost if isinstance(cost, (float, int)) and cost >= 0 else bound
            if response.status_code in (400, 401, 402, 403, 404, 422) and not usage:
                charged = 0
            finish = [item.get("finish_reason") for item in payload.get("choices") or []]
            atomic_json(self.folder / f"{prefix}-receipt.json", {
                "hash": digest, "stage": stage, "charged_usd": charged, "usage": usage,
                "http": response.status_code, "finish": finish, "provider": payload.get("provider"),
                "response_model": payload.get("model"), "response_id": payload.get("id"),
            })
            if self.reuse_identical and response.status_code == 200 and finish == ["stop"]:
                self.replay.setdefault(digest, []).append(self.folder / f"{prefix}-response.json")
            if response.status_code in (401, 402, 403, 404):
                STOP.set()
            return response
        finally:
            self.budget.settle(bound, charged)


slots = Semaphore(4)
locks = tuple(Lock() for _ in range(64))
select = GraphDBKGStore._select


def fetch(store, query):
    for attempt in range(4):
        try:
            with slots, audit_scope(sparql_attempt=attempt + 1):
                return select(store, query)
        except (ConnectionError, Timeout):
            if attempt == 3:
                raise
            sleep(attempt + 1)


@lru_cache(maxsize=128)
def cached_select(endpoint, query):
    audit = RETRIEVAL_AUDIT.get()
    before = len(audit.queries) if audit is not None else 0
    result = fetch(GraphDBKGStore(endpoint), query)
    origin = {"run_id": audit.run_id, "query_id": audit.queries[-1]} if (
        audit is not None and len(audit.queries) > before
    ) else None
    return result, origin


def guarded_select(store, query):
    audit = RETRIEVAL_AUDIT.get()
    start = perf_counter() if audit is not None else None
    before = len(audit.queries) if audit is not None else 0
    origin = None
    error = None
    captured = store._captured_queries.get()
    try:
        if captured is not None:
            # Retain the executed SPARQL sequence for every retrieval branch.
            result = fetch(store, query)
            if audit is not None and len(audit.queries) > before:
                origin = {"run_id": audit.run_id, "query_id": audit.queries[-1]}
            return result
        key = (store.config.query_endpoint, query)
        with locks[hash(key) % len(locks)]:
            result, origin = cached_select(*key)
            return deepcopy(result)
    except Exception as exc:
        error = type(exc).__name__
        raise
    finally:
        if audit is not None:
            physical = audit.queries[before:]
            audit.queries.append(audit.emit(
                "sparql_logical", sparql=query, physical_attempts=physical, origin=origin,
                cache_policy="bypassed_for_branch" if captured is not None else "lru_128",
                cache_hit=captured is None and not physical and error is None,
                exception=error, duration_seconds=perf_counter() - start,
                projected_rows=audit.content(json_bytes(result), "sparql-projected-rows")
                if origin is None and error is None else None,
            ))


def load_plan():
    data = read(INPUT)
    rows = data["rows"]
    assert len(rows) == len({row["chunk"]["chunk_id"] for row in rows}) == 754
    assert len({row["project"] for row in rows}) == 30
    assert all(chain.has_coded_gold(row["gold"]) for row in rows)
    provenance = GraphDBKGStore(ENDPOINT).snapshot_provenance(CLASSES)
    assert provenance["kg_snapshot_sha256"] == "d3e1176943c2911edec351b47cc596a015d82c801ae1b7461a4c0db59f79af84"
    collection = baseline._collection_identity(
        baseline.DEFAULT_QDRANT_URL, baseline.DEFAULT_COLLECTION,
        baseline.DEFAULT_DENSE_PROVIDER, baseline.DEFAULT_DENSE_MODEL, None,
    )
    assert collection["points_count"] == 9864
    assert collection["vector_config"]["sparse_vectors"]["sparse"]["modifier"].lower() == "idf"
    assert collection["embedding_digest"] == collection["seed"]["model_digest"]
    settings = dict(
        graphdb=provenance, qdrant=collection, model_key=MODEL,
        llm_config=models.resolve_llm_config(MODEL), classes=CLASSES, k=K,
        temperature=0, disambiguation_top_k=1, disambiguation_mode="llm",
        functional_group_top_k=None, caderno_top_k=None, component_top_k=None,
        input_sha256=sha256(INPUT.read_bytes()).hexdigest(),
        baseline_same_prompt_reuse=True,
        input_origins=dict(Counter(row["chunk"]["input_origin"] for row in rows)),
        unresolved_gold=data["gold_revision"]["unresolved_ids"],
        openrouter_max_price=RATES, spend_cap=12.63,
        code_sha256={
            str(path.relative_to(ROOT)): sha256(path.read_bytes()).hexdigest()
            for path in (Path(__file__).resolve(), ROOT / "src/config/models.py",
                         ROOT / "src/chain_kg/pipeline.py", ROOT / "src/chain_kg/benchmark_runner.py",
                         ROOT / "src/semantic_baseline/pipeline.py", ROOT / "src/semantic_baseline/prompts.py",
                         ROOT / "src/disambiguation_prompt_common.py")
        },
    )
    path = WORK / "manifest.json"
    if path.exists():
        assert read(path) == settings, "A campanha existente tem outra configuração"
    else:
        atomic_json(path, settings)
    gold = {row["chunk"]["chunk_id"]: row["gold"] for row in rows}
    plans = {}
    for arm, variants in EXPERIMENTS.items():
        runner = chain if arm == "chain-kg" else baseline
        plans[arm] = {
            k: runner.save_plan(runner.RESULTS_DIR / runner.get_experiment_folder(MODEL, variant, PROJECT),
                                [row["chunk"] for row in rows], gold, dict(settings, arm=arm, candidate_k=k), 1, True)
            for k, variant in variants.items()
        }
    return rows, provenance, plans


def candidate_store():
    if not hasattr(STATE, "search"):
        q = QdrantSinapi(
            dense_provider=baseline.DEFAULT_DENSE_PROVIDER, dense_model=baseline.DEFAULT_DENSE_MODEL,
            dense_size=baseline.DEFAULT_DENSE_VECTOR_SIZE, collection_name=baseline.DEFAULT_COLLECTION,
            qdrant_url=baseline.DEFAULT_QDRANT_URL,
        )
        q._build_vector_store = lru_cache(maxsize=3)(q._build_vector_store)
        q.instrument_embeddings(cache_size=4)
        STATE.search = q
    return STATE.search


def retrieve(text, arm, k):
    docs = candidate_store().similarity_search(
        text.strip(), k=k, mode=arm, metadata_any_filters=_class_filter_options(CLASSES), deduplicate=True,
    )
    return [_candidate_from_document(doc, rank=i) for i, doc in enumerate(docs, 1)]


def preserve_pending_trace(path):
    """Retain the trace of an earlier attempt before reusing the condition path."""
    if not path.is_file():
        return
    previous = path.read_bytes()
    fingerprint = sha256(previous).hexdigest()
    archived = path.with_name(f"{path.name}.{fingerprint}.retomada")
    if not archived.is_file():
        atomic_bytes(archived, previous)
    elif archived.read_bytes() != previous:
        raise ValueError(f"Rastro anterior divergente: {archived.name}")


def main(args):
    rows, provenance, plans = load_plan()
    budget = Budget(min(args.cap, 12.63))
    factory = models.ChatOpenAI

    def model_client(**kwargs):
        return factory(**kwargs, http_client=STATE.client, timeout=180, max_retries=0)

    def run(row):
        chunk, gold = row["chunk"], row["gold"]
        ident = chunk["chunk_id"]
        counts = Counter()
        for arm in args.arms:
            if STOP.is_set():
                break
            runner = chain if arm == "chain-kg" else baseline
            variants = EXPERIMENTS[arm]
            pending = [k for k in K if not runner.is_completed(
                MODEL, ident, variants[k], PROJECT, planned_input=plans[arm][k][ident])]
            if not pending:
                continue
            for k in pending:
                if plans[arm][k][ident].get("condition"):
                    preserve_pending_trace(runner.get_trace_path(MODEL, ident, variants[k], PROJECT))
            options = dict(model_key=MODEL, project_name=PROJECT, temperature=0,
                           reasoning_effort=None, disambiguation_mode="llm", disambiguation_top_k=1,
                           langfuse_enabled=False, local_trace_enabled=True)
            def persist(k, result):
                plan = plans[arm][k][ident]
                result.update(experiment_fingerprint=plan["fingerprint"],
                              input_origin=chunk["input_origin"], source_project=row["project"], region=row["region"])
                if condition := plan.get("condition"):
                    result["condition"] = condition
                    if result["trace"].get("path"):
                        result["trace"]["campaign_relative_path"] = (
                            Path(result["trace"]["path"]).relative_to(WORK.parent).as_posix()
                        )
                runner.save_result(MODEL, ident, result, variants[k], PROJECT)
                counts[result["status"]] += 1

            lane = "chain-kg" if arm == "chain-kg" else "baseline"
            with httpx.Client(transport=Capture(WORK / "http" / f"{lane}-{ident}", budget, lane == "baseline"),
                              trust_env=False) as client:
                STATE.client = client
                if arm == "chain-kg":
                    outputs = chain.run_benchmark_chunk_item_variants(
                        chunk, gold, **options, experiment_ids_by_limit=variants, graphdb_endpoint=ENDPOINT,
                        kg_provenance=provenance, limit_candidates_values=pending, functional_group_top_k=None,
                        caderno_top_k=None, component_top_k=None, allowed_sinapi_classes=CLASSES,
                    )
                else:
                    outputs = {}
                    for k in pending:
                        if STOP.is_set():
                            break
                        precomputed_retrieval = None
                        if RETRIEVAL_AUDIT_DIR is not None:
                            started = perf_counter()
                            with audit_run(RETRIEVAL_AUDIT_DIR, service_id=ident, model=MODEL, method=arm, limits=[k],
                                           experiment=variants[k]) as evidence:
                                candidates = retrieve(chunk["text"], arm, k)
                            precomputed_retrieval = evidence.reference | {"duration_seconds": perf_counter() - started}
                        else:
                            candidates = retrieve(chunk["text"], arm, k)
                        outcome = baseline.run_benchmark_chunk_item(
                            chunk, gold, **options, experiment_id=variants[k], collection_name=baseline.DEFAULT_COLLECTION,
                            qdrant_url=baseline.DEFAULT_QDRANT_URL, dense_provider=baseline.DEFAULT_DENSE_PROVIDER,
                            dense_model=baseline.DEFAULT_DENSE_MODEL, dense_vector_size=baseline.DEFAULT_DENSE_VECTOR_SIZE,
                            dense_base_url=None, dense_api_key=None, retrieval_mode=arm, top_k=k,
                            sinapi_classes=CLASSES, precomputed_candidates=candidates,
                            **({"precomputed_retrieval": precomputed_retrieval} if precomputed_retrieval is not None else {}),
                        )
                        persist(k, outcome)
            for k, result in outputs.items():
                persist(k, result)
            print("CASE", arm, ident, dict(counts), f"USD {budget.spent:.5f}", flush=True)

    if args.pilot:
        work = []
        for origin in ("memorial", "quantitativos"):
            pool = sorted((r for r in rows if r["chunk"]["input_origin"] == origin),
                          key=lambda r: (len(r["chunk"]["text"]), r["chunk"]["chunk_id"]))
            work.extend(pool[int((i + .5) * len(pool) / 6)] for i in range(6))
    else:
        work = rows[args.start:args.end]
    with (patch.object(models, "ChatOpenAI", model_client),
          patch.object(GraphDBKGStore, "_select", guarded_select),
          ThreadPoolExecutor(max_workers=args.workers) as pool):
        for _ in pool.map(run, work):
            pass
    for arm in args.arms:
        runner = chain if arm == "chain-kg" else baseline
        for variant in EXPERIMENTS[arm].values():
            runner.save_report(MODEL, variant, PROJECT)
    print("ACCOUNTED", budget.spent, "STOPPED", STOP.is_set(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--end", type=int, default=754)
    parser.add_argument("--cap", type=float, default=12.60)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--arms", nargs="+", choices=list(EXPERIMENTS), default=list(EXPERIMENTS))
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    with (WORK / "campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        main(args)
