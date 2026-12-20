"""Run both OpenRouter models on the frozen 754 gold services."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import cache
import json
import os
from pathlib import Path
import random
from threading import Event, local
from unittest.mock import patch

import httpx
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

import testar_modelos_openrouter as bench

exp, diag, pilot = bench.exp, bench.diag, bench.pilot
WORK = exp.WORK / "inkling-qwen-integral"
REPORT = exp.HERE / "resultado-inkling-qwen-integral.json"
MODELS = {
    "inkling-medium": ("thinkingmachines/inkling-2-mini", {"effort": "medium"}, .15, .60, None),
    "qwen-limite-atributos": ("qwen/qwen3.8-flash", {"enabled": True}, .15, .47, 2048),
}


def fixture():
    _, _, source, cases, _ = bench.wire.chain.campaign()
    historical = {r["id"]: r for r in exp.load(bench.wire.chain.REPORT)["cases"]}
    assert cases.keys() == historical.keys()
    config = {**pilot.SETTINGS, "kg_path": str(exp.KG), "model_key": "openrouter-integral",
              "reasoning_effort": None}
    frozen = dict(input_sha256=exp.digest(exp.INPUT), kg_sha256=exp.digest(exp.KG),
                  pipeline_sha256=exp.digest(exp.ROOT / "src/chain_kg/pipeline.py"),
                  models={arm: list(values) for arm, values in MODELS.items()},
                  output=bench.OUTPUT, configuration=config,
                  cases=[{name: r[name] for name in ("id", "origin", "project", "region", "expected_class")}
                         for r in historical.values()])
    path = WORK / "manifesto.json"
    if path.exists():
        assert exp.load(path) == frozen
    else:
        diag.save(path, frozen)
    return source, frozen


class StopBudget(RuntimeError):
    pass


class SharedBudget(bench.Budget):
    def __init__(self, cap, spent):
        super().__init__()
        self.cap, self.accounted = cap, spent
        self.stopped = Event()

    def reserve(self, bound):
        with self.lock:
            if self.stopped.is_set() or self.accounted + bound > self.cap:
                self.stopped.set()
                raise StopBudget("campaign budget reached")
            self.accounted += bound


class CampaignCapture(bench.Capture):
    def __init__(self, folder, budget, rates, attribute_budget, prepare_body=None):
        super().__init__(folder, budget, rates, attribute_budget)
        ledger = folder / "ledger.json"
        self.calls = exp.load(ledger) if ledger.exists() else []
        self.replayed = 0
        self.initial = len(self.calls)
        self.retry_needed = False
        self.prepare_body = prepare_body

    def handle_request(self, request):
        if self.prepare_body is not None:
            body = json.loads(request.content)
            self.prepare_body(body)
            headers = {key: value for key, value in request.headers.items() if key != "content-length"}
            request = httpx.Request(request.method, request.url, json=body, headers=headers,
                                    extensions=request.extensions)
        if self.replayed < self.initial:
            saved = self.calls[self.replayed]
            assert saved["state"] == "received"
            index = self.replayed + 1
            old = exp.load(self.folder / f"{index:02d}-request.json")
            body = json.loads(request.content)
            body["max_tokens"] = body.pop("max_completion_tokens", body.get("max_tokens"))
            if self.attribute_reasoning_budget and saved["stage"] == "AttributeResolutionResult":
                body["reasoning"]["max_tokens"] = self.attribute_reasoning_budget
            assert body == old
            self.replayed += 1
            return httpx.Response(saved["http_status"], json=exp.load(self.folder / f"{index:02d}-response.json"))
        for archive in self.folder.glob("interrompida-pela-pausa*.json"):
            record = exp.load(archive)
            if len(self.calls) + 1 == record["index"]:
                body = json.loads(request.content)
                body["max_tokens"] = body.pop("max_completion_tokens", body.get("max_tokens"))
                assert body == record["request"], "Recovery call must match the original request."
        try:
            response = super().handle_request(request)
        except StopBudget:
            self.retry_needed = True
            raise
        if response.status_code == 402:
            self.budget.stopped.set()
        return response


def archive_interrupted_inkling():
    folders = WORK / "casos/inkling-medium"
    for ledger in folders.glob("*/ledger.json"):
        folder = ledger.parent
        if (folder / "resultado.json").exists():
            continue
        calls = exp.load(ledger)
        if not calls or all(c["state"] == "received" for c in calls):
            continue
        prefix, pending = calls[:-1], calls[-1]
        assert all(c["state"] == "received" for c in prefix) and pending["state"] == "reserved"
        index = len(calls)
        original = folder / f"{index:02d}-request.json"
        # A never-saved response has no provider generation ID for retrieving its content.
        assert original.exists() and not (folder / f"{index:02d}-response.json").exists()
        record = dict(index=index, reserved_call=pending, request=exp.load(original))
        archive = folder / "interrompida-pela-pausa.json"
        if archive.exists():
            assert exp.load(archive) == record
        else:
            diag.save(archive, record)
        diag.save(ledger, prefix)


def interrupted_reservations(arm=None):
    root = WORK / "casos"
    archives = ((root / arm).glob("*/interrompida-pela-pausa*.json") if arm
                else root.glob("*/*/interrompida-pela-pausa*.json"))
    return sum(exp.load(path)["reserved_call"]["bound_usd"] for path in archives)


def execute(additional_budget, workers, selected_arms, *, recover_inkling=False, recover=None,
            service_tier=None, prepare_body=None, transport_factory=None):
    source, manifest = fixture()
    load_dotenv(exp.ROOT / ".env")
    key = os.environ["OPENROUTER_API_KEY"]
    with httpx.Client(headers={"Authorization": f"Bearer {key}"}, timeout=15, trust_env=False) as client:
        balance = client.get(bench.BASE_URL + "/credits").raise_for_status().json()["data"]
    available = balance["total_credits"] - balance["total_usage"]
    assert 0 < additional_budget < available, (additional_budget, available)
    with bench.wire.exclusive_lock(WORK / "execute.lock"):
        if recover_inkling:
            assert selected_arms == ("inkling-medium",)
            archive_interrupted_inkling()
        if recover is not None:
            recover()
        ledgers = [call for path in (WORK / "casos").glob("*/*/ledger.json") for call in exp.load(path)]
        spent = sum(c["cost_usd"] if c.get("cost_usd") is not None else c["bound_usd"] for c in ledgers)
        spent += interrupted_reservations()
        budget = SharedBudget(spent + additional_budget, spent)
        store = exp.p.build_store(kg_backend="local", kg_path=exp.KG)
        pilot.index_search(store)
        state = local()

        def run_case(arm, ident):
            folder = WORK / "casos" / arm / ident
            result = folder / "resultado.json"
            if result.exists() or budget.stopped.is_set():
                return
            entry = source[ident]
            model, reasoning, rate_in, rate_out, attribute_budget = MODELS[arm]
            capture = CampaignCapture(folder, budget, (rate_in, rate_out), attribute_budget, prepare_body)
            if transport_factory is not None:
                capture.transport.close()
                capture.transport = transport_factory()
            if any(c["state"] != "received" for c in capture.calls):
                diag.save(folder / "incerto.json", {"case": ident, "arm": arm})
                return
            extra = {"reasoning": reasoning.copy(), "usage": {"include": True}, "provider": {
                "require_parameters": True, "max_price": {"prompt": rate_in, "completion": rate_out},
            }}
            if service_tier is not None:
                extra["service_tier"] = service_tier
            with httpx.Client(transport=capture, timeout=180, trust_env=False) as client:
                state.llm = ChatOpenAI(model=model, api_key=key, base_url=bench.BASE_URL, temperature=0,
                                       max_tokens=bench.OUTPUT, max_retries=0, http_client=client, extra_body=extra)
                with exp.focused_service_input(entry["chunk"]["text"]):
                    row = pilot.benchmark_runner.run_benchmark_chunk_item(
                        entry["chunk"], entry["gold"], experiment_id=arm, project_name=entry["project"],
                        **manifest["configuration"])
            if capture.retry_needed:
                return
            assert capture.replayed == capture.initial
            diag.save(result, row)
            print(f"RESULTADO {arm} {ident} {row['status']}", flush=True)

        ids = sorted(source)
        random.Random(exp.SEED).shuffle(ids)
        with (patch.object(exp.p, "get_llm", lambda *a, **k: state.llm),
              patch.object(exp.p, "build_store", return_value=store),
              patch.object(exp.p, "_component_catalog_context", cache(exp.p._component_catalog_context)),
              patch.object(pilot.benchmark_runner, "TRACES_DIR", WORK / "traces"),
              ThreadPoolExecutor(max_workers=workers) as pool):
            jobs = [pool.submit(run_case, arm, ident) for ident in ids for arm in selected_arms]
            for job in as_completed(jobs):
                job.result()
        print(f"Saldo contabilizado na campanha: US$ {budget.accounted:.4f}.", flush=True)
    summarize(selected_arms)


def summarize(selected_arms=None, *, manifest_path=None):
    source, manifest = fixture()
    models = {arm: MODELS[arm] for arm in (selected_arms or MODELS)}
    report_path = REPORT
    if WORK.name == "inkling-qwen-integral" and tuple(models) == ("inkling-medium",):
        report_path = exp.HERE / "resultado-inkling-medium-integral.json"
    with patch.object(bench, "WORK", WORK), patch.object(bench, "REPORT", report_path), patch.object(
        bench, "MODELS", {arm: (model, True, p, c) for arm, (model, _, p, c, _) in models.items()}
    ):
        paths = {arm: {p.parent.name for p in (WORK / "casos" / arm).glob("*/resultado.json")} for arm in models}
        print({arm: len(ids) for arm, ids in paths.items()}, flush=True)
        if any(ids != source.keys() for ids in paths.values()):
            return
        plan = dict(cases=manifest["cases"], credits_before=None,
                    attribute_reasoning_budgets={arm: values[-1] for arm, values in models.items()})
        # The campaign budget is enforced on each wire call. Summarize the actual accounted total.
        plan["budget"] = sum(
            c["cost_usd"] if c.get("cost_usd") is not None else c["bound_usd"]
            for arm in models for path in (WORK / "casos" / arm).glob("*/ledger.json")
            for c in exp.load(path)
        )
        diag.save(WORK / "plano.json", plan)
        bench.summarize()
        report = exp.load(report_path)
        report["manifest_sha256"] = exp.digest(manifest_path or WORK / "manifesto.json")
        report["configurations"] = {arm: manifest["models"][arm] for arm in models}
        report["interrupted_requests_reserved_usd"] = {arm: interrupted_reservations(arm) for arm in models}
        for arm, rows in report["models"].items():
            for case in rows["cases"]:
                ident = case["id"]
                raw = exp.load(WORK / "casos" / arm / ident / "resultado.json")
                gold, = source[ident]["gold"]["gold_items"]
                assert raw["gold_items"] == [gold]
                expected = gold["gold_classification"]
                item = (raw["pipeline_result"] or [{}])[0]
                cls, group, book, comps = (expected[k] for k in
                    ("classe_sinapi", "grupo_funcional_id", "caderno", "componente_normalizado"))
                classes = (item.get("sinapi_classification") or {}).get("classes", [])
                groups = (item.get("functional_group_classification") or {}).get("groups", [])
                books = (item.get("caderno_classification") or {}).get("items", [])
                branches = [b for b in item.get("component_branches", [])
                            if (b["caderno"], b["grupo_funcional_id"]) == (book, group)
                            and (b.get("normalized_component") or b["componente"]) in comps]
                trace = exp.load(Path(raw["trace"]["path"]))
                assert trace["status"] == raw["status"]
                steps = trace["steps"]
                case["reached"] = sorted({s["step"] for s in steps})
                if raw["status"] == "error":
                    completed = {s["step"]: s["output"] for s in steps if s.get("output") and not s.get("error")}
                    classes = completed.get("classification_sinapi_class", {}).get("classes", [])
                    groups = completed.get("functional_group_classification", {}).get("groups", [])
                    books = completed.get("caderno_classification_by_functional_group", {}).get("items", [])
                    matches = {c["componente"] for c in completed.get("component_resolution_by_caderno", {})
                               .get("component_candidates", []) if (c["caderno"], c.get("grupo_funcional_id"))
                               == (book, group) and c["componente"] in comps}
                    branches = [{"attributes": {a["name"]: a["value"] for a in step["output"]["attributes"]
                                                if a.get("value") is not None}}
                                for step in steps if step["step"] == "attribute_resolution"
                                and step.get("output") and not step.get("error")
                                and step["metadata"].get("caderno") == book
                                and step["metadata"].get("componente") in matches]
                case["stages"] = dict(
                    classe=any(c["codigo"] == cls for c in classes),
                    grupo=any((g["classe"], g["grupo_funcional_id"]) == (cls, group) for g in groups),
                    caderno=any((c["caderno"], c.get("grupo_funcional_id")) == (book, group) for c in books),
                    componente=bool(branches) if raw["status"] == "success" else bool(matches),
                    atributos_exatos=any(b["attributes"] == gold["gold_extraction"] for b in branches),
                    codigo_no_pool=case["pool_hit"],
                    codigo_final=case["correct"],
                )
            rows["stage_reached"] = Counter(name for c in rows["cases"] for name in c["reached"])
            rows["by_stage_gold"] = {field: sum(c["stages"][field] for c in rows["cases"])
                                      for field in rows["cases"][0]["stages"]}
            rows["by_origin"] = {origin: dict(n=len(subset), correct=sum(r["correct"] for r in subset),
                                              outcomes=Counter(r["status"] for r in subset),
                                              stages={field: sum(r["stages"][field] for r in subset)
                                                      for field in subset[0]["stages"]})
                                 for origin in sorted({r["origin"] for r in rows["cases"]})
                                 if (subset := [r for r in rows["cases"] if r["origin"] == origin])}
        diag.save(report_path, report)


def status():
    manifest = exp.load(WORK / "manifesto.json")
    expected = {r["id"] for r in manifest["cases"]}
    for arm in MODELS:
        folders = WORK / "casos" / arm
        paths = list(folders.glob("*/resultado.json"))
        assert {p.parent.name for p in paths} <= expected
        results = [exp.load(p) for p in paths]
        calls = [c for p in folders.glob("*/ledger.json") for c in exp.load(p)]
        errors = Counter(f"{c['stage']} / {c['response_status']}" for c in calls
                         if c["state"] == "received" and c["response_status"] != "valid")
        print(json.dumps(dict(model=arm, planned=len(expected), recorded=len(results),
                              cases_by_execution_status=Counter(r["status"] for r in results),
                              calls_by_failure=errors,
                              billed_usd=round(sum(c.get("cost_usd") or 0 for c in calls), 6)),
                         ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "run", "status", "summary"))
    parser.add_argument("--budget", type=float)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--only", choices=tuple(MODELS), action="append")
    parser.add_argument("--recover-inkling", action="store_true")
    args = parser.parse_args()
    if args.phase == "prepare":
        _, manifest = fixture()
        print(len(manifest["cases"]), Counter(r["origin"] for r in manifest["cases"]), manifest["models"])
    elif args.phase == "status":
        status()
    elif args.phase == "run":
        if args.budget is None or args.budget <= 0 or args.workers < 2:
            parser.error("run requires --budget > 0 and at least two workers")
        if args.recover_inkling and args.only != ["inkling-medium"]:
            parser.error("--recover-inkling requires --only inkling-medium")
        execute(args.budget, args.workers, tuple(dict.fromkeys(args.only or MODELS)),
                recover_inkling=args.recover_inkling)
    else:
        summarize(args.only)
