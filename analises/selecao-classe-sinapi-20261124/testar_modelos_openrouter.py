"""Small compatibility screen using the existing Chain KG and OpenRouter."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import cache
import json
import os
from statistics import median
from threading import Lock, local
from unittest.mock import patch

import httpx
from dotenv import load_dotenv
from jsonschema import Draft202012Validator
from langchain_openai import ChatOpenAI

import testar_escopo_caderno as reuse

exp, wire, diag = reuse.exp, reuse.wire, reuse.diag
pilot = wire.pilot
WORK = exp.WORK / "compatibilidade-openrouter"
REPORT = exp.HERE / "resultado-compatibilidade-openrouter.json"
BASE_URL = "https://openrouter.ai/api/v1"
BUDGET = 1.21
OUTPUT = pilot.OUTPUT_LIMIT
MODELS = {
    "inkling": ("thinkingmachines/inkling-2-mini", None, .15, .60),
    "hy4": ("tencent/hy4-flash", None, .07, .281),
    "qwen-thinking": ("qwen/qwen3.8-flash", True, .15, .47),
    "qwen-sem-thinking": ("qwen/qwen3.8-flash", False, .15, .47),
}


def sample(source, excluded_ids=()):
    available = [r for r in exp.load(wire.chain.REPORT)["cases"] if r["outcome"] == "correct" and r["id"] not in excluded_ids]
    chosen = []
    for origin in ("memorial", "quantitativos"):
        for profile in ("curto", "longo", "muitos_candidatos", "medio"):
            projects = {r["project"] for r in chosen}
            classes = {r["expected_class"] for r in chosen}
            candidates = [r for r in available if r["origin"] == origin and r["project"] not in projects]
            if profile == "curto":
                rank = lambda r: len(source[r["id"]]["chunk"]["text"])
            elif profile == "longo":
                rank = lambda r: -len(source[r["id"]]["chunk"]["text"])
            elif profile == "muitos_candidatos":
                rank = lambda r: -len(r["pool"])
            else:
                rank = lambda r: abs(len(source[r["id"]]["chunk"]["text"]) - 700)
            picked = min(candidates, key=lambda r: (r["expected_class"] in classes, rank(r), r["id"]))
            chosen.append({k: picked[k] for k in ("id", "origin", "project", "region", "expected_class")}
                          | {"profile": profile, "prior_pool_count": len(picked["pool"]),
                             "text_characters": len(source[picked["id"]]["chunk"]["text"])})
    assert len(chosen) == 8
    return chosen


class Budget:
    def __init__(self):
        self.lock = Lock()
        self.accounted = 0.0

    def reserve(self, bound):
        with self.lock:
            if self.accounted + bound > BUDGET:
                raise RuntimeError("campaign budget reached")
            self.accounted += bound

    def confirm(self, bound, actual):
        if actual is not None:
            with self.lock:
                self.accounted += actual - bound


def response_receipt(body, status_code, payload):
    schema = body["response_format"]["json_schema"]
    choice = next(iter(payload.get("choices", [])), {})
    usage = payload.get("usage") or {}
    message = choice.get("message") or {}
    reason = choice.get("finish_reason")
    if not 200 <= status_code < 300 or payload.get("error") or choice.get("error"):
        status = "provider_error"
    elif reason != "stop":
        status = "length" if reason == "length" else "other_finish"
    else:
        try:
            decoded = json.loads(message.get("content") or "")
        except (ValueError, TypeError):
            status = "invalid_json"
        else:
            status = ("valid" if Draft202012Validator(schema["schema"]).is_valid(decoded)
                      else "schema_mismatch")
    return dict(state="received", http_status=status_code, response_status=status,
                finish_reason=reason, provider=payload.get("provider"), model=payload.get("model"),
                usage=usage, reasoning_tokens=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                cost_usd=usage.get("cost"), request_sha256=wire.wire_digest(body))


class Capture(httpx.BaseTransport):
    def __init__(self, folder, budget, rates, attribute_reasoning_budget=None):
        self.folder, self.budget, self.rates = folder, budget, rates
        self.attribute_reasoning_budget = attribute_reasoning_budget
        self.calls = []
        self.transport = httpx.HTTPTransport(retries=0)

    def handle_request(self, request):
        assert request.method == "POST" and str(request.url) == f"{BASE_URL}/chat/completions"
        body = json.loads(request.content)
        schema = body["response_format"]["json_schema"]
        if self.attribute_reasoning_budget is not None and schema["name"] == "AttributeResolutionResult":
            assert body["reasoning"] == {"enabled": True}
            body["reasoning"]["max_tokens"] = self.attribute_reasoning_budget
        limit = body.pop("max_completion_tokens", body.get("max_tokens"))
        assert limit == OUTPUT and body["stream"] is False
        body["max_tokens"] = limit
        headers = {k: v for k, v in request.headers.items() if k != "content-length"}
        request = httpx.Request(request.method, request.url, headers=headers, json=body, extensions=request.extensions)
        bound = ((len(request.content) + 4096) * self.rates[0] + OUTPUT * self.rates[1]) / 1e6
        self.budget.reserve(bound)
        call = dict(stage=schema["name"], state="reserved", bound_usd=bound)
        self.calls.append(call)
        index = len(self.calls)
        ledger = self.folder / "ledger.json"
        diag.save(ledger, self.calls)
        diag.save(self.folder / f"{index:02d}-request.json", body)
        response = self.transport.handle_request(request)
        response.read()
        payload = response.json()
        diag.save(self.folder / f"{index:02d}-response.json", payload)
        call.update(response_receipt(body, response.status_code, payload))
        self.budget.confirm(bound, call["cost_usd"])
        diag.save(ledger, self.calls)
        return response

    def close(self):
        self.transport.close()


def run(*, excluded_ids=(), attribute_reasoning_budgets=None):
    load_dotenv(exp.ROOT / ".env")
    key = os.environ["OPENROUTER_API_KEY"]
    source = {r["chunk"]["chunk_id"]: r for r in exp.load(exp.INPUT)["rows"]}
    cases = sample(source, excluded_ids)
    variant_budgets = attribute_reasoning_budgets or {}
    store = exp.p.build_store(kg_backend="local", kg_path=exp.KG)
    pilot.index_search(store)
    state = local()
    budget = Budget()
    headers = {"Authorization": f"Bearer {key}"}
    with httpx.Client(headers=headers, timeout=15, trust_env=False) as client:
        balance = client.get(f"{BASE_URL}/credits").raise_for_status().json()["data"]
    available = balance["total_credits"] - balance["total_usage"]
    assert available > .10
    settings = dict(pilot.SETTINGS, model_key="openrouter-experimental", reasoning_effort=None)
    settings["temperature"] = 0
    with wire.exclusive_lock(WORK / "execute.lock"):
        assert not (WORK / "casos").exists(), "Existing execution must be audited before another paid run."
        diag.save(WORK / "plano.json", dict(cases=cases, models=MODELS, budget=BUDGET, credits_before=available,
                                              attribute_reasoning_budgets=variant_budgets))
        budget.accounted = max(0, BUDGET - available)

        def run_case(arm, case):
            ident = case["id"]
            model, thinking, input_rate, output_rate = MODELS[arm]
            entry = source[ident]
            folder = WORK / "casos" / arm / ident
            capture = Capture(folder, budget, (input_rate, output_rate), variant_budgets.get(arm))
            extra = {"usage": {"include": True}, "provider": {
                "require_parameters": True, "max_price": {"prompt": input_rate, "completion": output_rate},
            }}
            if thinking is not None:
                extra["reasoning"] = {"enabled": thinking}
            with httpx.Client(transport=capture, timeout=160, trust_env=False) as client:
                state.llm = ChatOpenAI(model=model, api_key=key, base_url=BASE_URL, temperature=0,
                                       max_tokens=OUTPUT, max_retries=0, http_client=client, extra_body=extra)
                with exp.focused_service_input(entry["chunk"]["text"]):
                    row = pilot.benchmark_runner.run_benchmark_chunk_item(
                        entry["chunk"], entry["gold"], experiment_id=arm,
                        project_name=entry["project"], **settings)
            diag.save(folder / "resultado.json", row)
            print(arm, ident, row["status"], len(capture.calls), flush=True)

        with (patch.object(exp.p, "get_llm", lambda *a, **k: state.llm),
              patch.object(exp.p, "build_store", return_value=store),
              patch.object(exp.p, "_component_catalog_context", cache(exp.p._component_catalog_context)),
              patch.object(pilot.benchmark_runner, "TRACES_DIR", WORK / "traces"),
              ThreadPoolExecutor(max_workers=8) as pool):
            tasks = [pool.submit(run_case, arm, case) for case in cases for arm in MODELS]
            for task in tasks:
                task.result()
    summarize()


def summarize():
    plan = exp.load(WORK / "plano.json")
    models = {}
    for arm, (model, thinking, _, _) in MODELS.items():
        rows = []
        for case in plan["cases"]:
            folder = WORK / "casos" / arm / case["id"]
            row = exp.load(folder / "resultado.json")
            ledger = folder / "ledger.json"
            calls = exp.load(ledger) if ledger.exists() else []
            assert all(c["model"] == model for c in calls if c.get("response_status") == "valid")
            item = (row["pipeline_result"] or [{}])[0]
            decision = (item.get("disambiguation") or {}).get("candidates", [])
            pool = {str(c["codigo_sinapi"]) for c in item.get("candidates", [])}
            accepted = {str(c["code"]) for g in row["gold_items"] for c in g["gold_disambiguation"]}
            answer = {str(c["code"]) for c in decision}
            raw_answer, unknown_books = set(), set()
            for index, call in enumerate(calls, 1):
                if call.get("response_status") != "valid":
                    continue
                if call["stage"] not in ("DisambiguationResultTop1", "CadernoClassificationResult"):
                    continue
                raw = exp.load(folder / f"{index:02d}-response.json")
                structured = json.loads(raw["choices"][0]["message"]["content"])
                if call["stage"] == "DisambiguationResultTop1":
                    raw_answer.update(str(c["code"]) for c in structured["candidates"])
                else:
                    request = exp.load(folder / f"{index:02d}-request.json")
                    prompt = request["messages"][0]["content"]
                    if isinstance(prompt, list):
                        prompt = "".join(block["text"] for block in prompt)
                    context = prompt.split("Cadernos técnicos disponíveis,", 1)[1].split("\nTexto do chunk:", 1)[0]
                    allowed_books = {json.loads(line)["caderno"] for line in context.splitlines()
                                     if line.startswith('{"caderno":')}
                    assert allowed_books
                    unknown_books.update(c["caderno"] for c in structured["items"]
                                         if c["caderno"].strip() not in allowed_books)
            stage_status = ("error" if row["status"] != "success" else
                            "decision" if answer else "empty_decision" if "disambiguation" in item
                            and not item.get("failure_stage") else "early_stop")
            rows.append(dict(case, status=stage_status, execution=row["status"],
                             error=row["error"], failure_stage=item.get("failure_stage"),
                             calls=calls, out_of_pool=sorted(answer-pool), raw_out_of_pool=sorted(raw_answer-pool), unknown_caderno_ids=sorted(unknown_books),
                             correct=bool(answer & accepted), pool_hit=bool(pool & accepted),
                             final=sorted(answer), duration_seconds=row["elapsed_seconds"]))
        calls = [c for r in rows for c in r["calls"]]
        attribute_budget = plan.get("attribute_reasoning_budgets", {}).get(arm)
        models[arm] = dict(model=model, thinking_requested=thinking, attribute_reasoning_budget=attribute_budget,
                           cases=rows,
                           completed=Counter(r["status"] for r in rows),
                           by_call_status=Counter(c.get("response_status", c["state"]) for c in calls),
                           by_stage={stage: Counter(c.get("response_status", c["state"]) for c in calls if c["stage"] == stage)
                                     for stage in sorted({c["stage"] for c in calls})},
                           reasons=Counter("unknown" if c.get("reasoning_tokens") is None else
                                           "positive" if c["reasoning_tokens"] else "zero" for c in calls),
                           correct=sum(r["correct"] for r in rows), out_of_pool=sum(bool(r["out_of_pool"]) for r in rows),
                           raw_out_of_pool=sum(bool(r["raw_out_of_pool"]) for r in rows),
                           cases_with_unknown_caderno=sum(bool(r["unknown_caderno_ids"]) for r in rows),
                           median_duration_seconds=median(r["duration_seconds"] for r in rows),
                           providers=Counter(c["provider"] for c in calls if c.get("provider")),
                           cost_usd=sum(c["cost_usd"] or 0 for c in calls if "cost_usd" in c),
                           budget_accounted_usd=sum(c["bound_usd"] if c.get("cost_usd") is None else c["cost_usd"] for c in calls))
    total = sum(r["budget_accounted_usd"] for r in models.values())
    assert total <= plan["budget"] + 1e-9
    diag.save(REPORT, dict(sample=plan["cases"], budget=plan["budget"], total_accounted_usd=total,
                           starting_credits=plan["credits_before"], models=models))
    print({k: {key: r[key] for key in ("completed", "by_call_status", "reasons", "correct", "cost_usd")}
           for k, r in models.items()}, flush=True)


if __name__ == "__main__":
    import sys
    if "--summary" in sys.argv:
        summarize()
    else:
        run()
