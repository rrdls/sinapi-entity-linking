"""Experimento pareado da seleção de classe, usando somente a chamada dessa etapa."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import subprocess
import sys

import httpx
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from chain_kg import pipeline as p
from chain_kg import stage_diagnostics as diag
from chain_kg.qdrant_documents import build_chain_kg_service_documents
from disambiguation_prompt_common import focused_service_input

WORK = ROOT / "dados-locais" / HERE.name
INPUT = ROOT / "dados-locais/segunda-rodada-chain-kg/integral-entradas.json"
ERRORS = ROOT / "analises/experimentos-matriz-por-servico/analise-erros-chain-kg"
KG = ROOT / "src/sinapi_graphdb/kg/sinapi_kg.ttl"
CLASSES = ("PARE", "PISO", "REVE", "PINT", "ESQV", "IMPE", "COBE", "PAVI", "DROP", "INHI", "INEL")
MODEL = "gpt-5.4-nano"
SEED = 20261124
ORIGINAL = p.SINAPI_CLASSIFICATION_PROMPT
FOCUS = ORIGINAL.replace(
    "5. Não invente classe. Use exatamente um código listado.",
    "5. Use um código permitido por item da lista. Ordene as classes pela compatibilidade com o alvo.",
).replace(
    "7. Em trecho, copie a frase ou expressão que sustenta a classe.",
    "7. Compare a ação prescrita, seu objeto e sua aplicação com o escopo das classes. "
    "Material, sistema atendido e objetos citados no contexto ajudam a interpretar a ação. "
    "Uma menção isolada a esses elementos é insuficiente para definir a classe. "
    "Se mais de uma classe for plausível para o mesmo alvo, preserve apenas as alternativas "
    "sustentadas por evidência textual e pelo escopo do catálogo. "
    "Em trecho, copie a frase ou expressão que sustenta cada classe.",
)
TEMPLATES = dict(original=ORIGINAL, catalogo=ORIGINAL, alvo=FOCUS, combinado=FOCUS)


def load(path):
    return json.loads(path.read_text())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def partition(rows):
    rng = random.Random(SEED)
    projects = sorted({row["project"] for row in rows})
    errors = [row for row in rows if row["stratum"] == "erro_de_classe"]
    total_errors = Counter(row["origin"] for row in errors)

    def imbalance(holdout):
        subset = [row for row in errors if row["project"] in holdout]
        counts = Counter(row["origin"] for row in subset)
        classes = {code for row in subset for code in row["expected"]}
        return sum(abs(counts[o] - n * .35) for o, n in total_errors.items()) + 2 * (6 - len(classes))

    holdout = min((set(rng.sample(projects, 10)) for _ in range(2500)), key=imbalance)
    for row in rows:
        row["split"] = "reserva" if row["project"] in holdout else "desenvolvimento"
    cases = list(errors)
    for split, target in (("desenvolvimento", 36), ("reserva", 24)):
        eligible = [row for row in rows if row["stratum"] == "controle" and row["split"] == split]
        rng.shuffle(eligible)
        selected = []
        by_project = Counter()
        by_origin = Counter()
        by_class = Counter()
        while len(selected) < target:
            row = min(eligible, key=lambda r: (
                by_origin[r["origin"]], by_project[r["project"]],
                min(by_class[c] for c in r["expected"]), by_class[r["expected"][0]],
            ))
            eligible.remove(row)
            selected.append(row)
            by_origin[row["origin"]] += 1
            by_project[row["project"]] += 1
            by_class.update(row["expected"])
        cases.extend(selected)
    return sorted(cases, key=lambda row: row["id"])


def prepare():
    if (WORK / "planejamento.json").exists():
        raise FileExistsError("Planejamento congelado. Consulte o arquivo em dados-locais.")
    report = load(ERRORS / "fechamento-metodologico-evidencias.json")
    assert digest(KG) == report["kg_sha256"]
    original_report = load(ERRORS / "diagnostico-rodada-original.json")
    cut_ids = {row["id"] for row in original_report["candidate_limit"]["cases"]}
    errors = {row["id"] for row in report["empty_cases"] if row["first_loss"] == "classe"}
    errors.update(row["chunk_id"] for row in load(ERRORS / "casos.json")["cases"]
                  if row["diagnosis"] == "classe" and row["chunk_id"] not in cut_ids)
    assert len(errors) == 52
    store = p.build_store(kg_backend="local", kg_path=KG)
    descriptions = store.list_sinapi_classes()
    normal = {c: descriptions[c] for c in CLASSES}
    assert all("\n  Escopo:" in value for value in normal.values())
    groups = defaultdict(set)
    for group in store.list_functional_groups():
        label = group["grupo_funcional_label"]
        if label:
            groups[group["classe"]].add(label.strip())
    enriched = {c: f"{definition}\n  Famílias do catálogo: {', '.join(sorted(groups[c]))}."
                for c, definition in normal.items()}
    assert all(groups[c] for c in CLASSES)
    catalog = defaultdict(set)
    for doc in build_chain_kg_service_documents(KG):
        catalog[doc.metadata["codigo_sinapi"]].update(doc.metadata["classe_sinapi"])
    rows = []
    input_rows = load(INPUT)["rows"]
    assert len(input_rows) == len({row["chunk"]["chunk_id"] for row in input_rows}) == 754
    for entry in input_rows:
        chunk = entry["chunk"]
        ident = chunk["chunk_id"]
        if entry["historic_provider"] != "OpenAI" or (ident not in errors and entry["historical"]["outcome"] != "correct"):
            continue
        text = chunk["text"].strip()
        assert sha256(chunk["text"].encode()).hexdigest() == chunk["text_sha256"]
        gold, = entry["gold"]["gold_items"]
        codes = [str(service["code"]) for service in gold["gold_disambiguation"]]
        assert all(catalog[code] for code in codes)
        expected = sorted(set().union(*(catalog[code] for code in codes)) & set(CLASSES))
        assert expected
        rows.append(dict(id=ident, project=entry["project"], origin=chunk["input_origin"],
                         stratum="erro_de_classe" if ident in errors else "controle",
                         expected=expected, text=text, text_sha256=chunk["text_sha256"]))

    cases = partition(rows)
    fake = httpx.Response(200, json=dict(
        id="offline", object="chat.completion", created=1, model=MODEL,
        choices=[dict(index=0, finish_reason="stop",
                      message=dict(role="assistant", content='{"classes":[]}'))],
    ))
    captured = []

    def capture(request):
        assert request.method == "POST" and request.url.path == "/v1/chat/completions"
        captured.append(json.loads(request.content))
        return fake

    original_factory = p.get_llm
    try:
        with httpx.Client(transport=httpx.MockTransport(capture)) as client:
            p.get_llm = lambda model_key, **opts: ChatOpenAI(
                model=MODEL, api_key="offline-capture", reasoning_effort=opts["reasoning_effort"],
                max_tokens=4096, service_tier="default", max_retries=0, http_client=client,
            )
            sample = cases[0]["text"]
            with focused_service_input(sample):
                p.classify_sinapi_classes(sample, model_key=diag.MODEL, kg_store=store,
                                         allowed_sinapi_classes=list(CLASSES), reasoning_effort="medium")
    finally:
        p.get_llm = original_factory
    wire, = captured
    assert len(wire["messages"]) == 1 and wire["model"] == MODEL
    assert wire["reasoning_effort"] == "medium" and wire["max_completion_tokens"] == 4096
    base_context = p._format_sinapi_class_context(normal)
    prompt_base = ORIGINAL.format(context=base_context, text=sample)
    header, suffix = wire["messages"][0]["content"].split(prompt_base)
    assert not suffix
    contexts = {"original": base_context, "alvo": base_context,
                "catalogo": p._format_sinapi_class_context(enriched),
                "combinado": p._format_sinapi_class_context(enriched)}
    diag.save(WORK / "planejamento.json", dict(
        source_sha256={str(path.relative_to(ROOT)): digest(path) for path in (INPUT, KG, Path(p.__file__))},
        excluded_historic_provider_errors=sorted(errors - {r["id"] for r in cases}),
        code_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        wire={k: v for k, v in wire.items() if k != "messages"},
        header=header, contexts=contexts, templates=TEMPLATES, cases=cases,
    ))
    print("Frozen:", dict(Counter((r["split"], r["stratum"]) for r in cases)))


def prompt(plan, arm, case):
    return plan["header"] + plan["templates"][arm].format(context=plan["contexts"][arm], text=case["text"])


def execute(split, arms, workers, *, plan=None):
    if plan is None:
        plan = load(WORK / "planejamento.json")
    jobs = [(arm, case) for arm in arms for case in plan["cases"] if case["split"] == split]
    random.Random(SEED).shuffle(jobs)
    load_dotenv(ROOT / ".env")
    key = os.environ["OPENAI_API_KEY"]

    def run(client, arm, case):
        output = WORK / "brutos" / arm / f'{case["id"]}.json'
        if output.exists():
            return "reaproveitado"
        body = dict(plan["wire"], messages=[dict(role="user", content=prompt(plan, arm, case))])
        response = client.post("https://api.openai.com/v1/chat/completions", json=body)
        if response.status_code != 200:
            raise RuntimeError(f"HTTP {response.status_code}, {arm}, {case['id']}")
        payload = response.json()
        assert payload["model"] in diag.DIAGNOSTIC_MODELS[diag.MODEL][:2]
        choice, = payload["choices"]
        status = choice["finish_reason"]
        parsed = []
        if status == "stop" and choice["message"].get("refusal"):
            status = "refusal"
        elif status == "stop":
            result = p.SinapiClassClassificationResult.model_validate_json(choice["message"]["content"])
            parsed = [r.codigo for r in result.classes]
        kept = sorted({r.strip().upper() for r in parsed} & set(CLASSES))
        diag.save(output, dict(arm=arm, id=case["id"], status=status, raw_codes=parsed, classes=kept,
                               request_sha256=sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(),
                               response=payload))
        return status

    with httpx.Client(headers={"Authorization": f"Bearer {key}"}, timeout=100, trust_env=False) as client:
        arm, case = jobs.pop(0)
        print("PREFLIGHT", run(client, arm, case), flush=True)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            pending = [pool.submit(run, client, arm, case) for arm, case in jobs]
            for n, task in enumerate(as_completed(pending), 2):
                task.result()
                if n % 10 == 0 or n == len(jobs) + 1:
                    print("PROGRESSO", n, len(jobs) + 1, flush=True)


def summarize():
    plan = load(WORK / "planejamento.json")
    results = {}
    for case in plan["cases"]:
        for arm in plan["templates"]:
            path = WORK / "brutos" / arm / f'{case["id"]}.json'
            if not path.exists():
                continue
            result = load(path)
            expected = set(case["expected"])
            classes = set(result["classes"])
            first = next((value.strip().upper() for value in result["raw_codes"]
                          if value.strip().upper() in CLASSES), None)
            results[case["id"], arm] = dict(
                id=case["id"], arm=arm, split=case["split"], stratum=case["stratum"],
                project=case["project"], origin=case["origin"], expected=case["expected"],
                classes=result["classes"], hit=bool(classes & expected), exact=classes == expected,
                extra=len(classes - expected), first_choice=first, first_hit=first in expected,
                status=result["status"], model=result["response"]["model"],
                usage=result["response"]["usage"], request_sha256=result["request_sha256"],
                text_sha256=case["text_sha256"], response_sha256=digest(path),
            )
    summary = {}
    for row in results.values():
        for stratum in ("total", row["stratum"]):
            group = summary.setdefault(f'{row["split"]}/{row["arm"]}/{stratum}', Counter())
            group.update(n=1, hit=int(row["hit"]), exact=int(row["exact"]), extras=row["extra"],
                         first_hit=int(row["first_hit"]), classes=len(row["classes"]),
                         empty=int(not row["classes"]), failures=int(row["status"] != "stop"))
            base = results.get((row["id"], "original"))
            if base and row["arm"] != "original":
                group.update(paired=1, gains=int(row["hit"] and not base["hit"]),
                             losses=int(base["hit"] and not row["hit"]))
    details = {}
    for row in results.values():
        for field, values in (
            ("origem", [row["origin"]]), ("classe_aceita", row["expected"]),
            ("obra", [row["project"]]),
        ):
            for value in values:
                group = details.setdefault(f'{row["split"]}/{row["arm"]}/{field}/{value}', Counter())
                group.update(n=1, hit=int(row["hit"]), extras=row["extra"])
    input_price, cached_price, output_price = diag.DIAGNOSTIC_MODELS[diag.MODEL][2]
    consumption = Counter()
    for row in results.values():
        u = row["usage"]
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        consumption.update(
            requests=1, input_tokens=u["prompt_tokens"], cached_input_tokens=cached,
            output_tokens=u["completion_tokens"], usd_estimate_standard=(
                (u["prompt_tokens"] - cached) * input_price + cached * cached_price
                + u["completion_tokens"] * output_price
            ),
        )
    doc = dict(config={k: v for k, v in plan.items() if k != "cases"},
               planned=Counter(f'{r["split"]}/{r["stratum"]}' for r in plan["cases"]),
               summary=dict(sorted(summary.items())),
               details=dict(sorted(details.items())), consumption=dict(consumption),
               cases=list(results.values()))
    holdout_record = WORK / "decisao-reserva.json"
    if holdout_record.exists():
        doc["holdout_selection"] = load(holdout_record)
    prompt_check = WORK / "proveniencia-prompts.json"
    if prompt_check.exists():
        doc["historical_prompt_check"] = load(prompt_check)
    diag.save(HERE / "resultados.json", doc)
    print(json.dumps(doc["summary"], ensure_ascii=False, indent=2))


def verify():
    plan = load(WORK / "planejamento.json")
    report = load(HERE / "resultados.json")
    cases = {row["id"]: row for row in plan["cases"]}
    development = {row["project"] for row in cases.values() if row["split"] == "desenvolvimento"}
    holdout = {row["project"] for row in cases.values() if row["split"] == "reserva"}
    assert len(development) == 19 and len(holdout) == 10 and not development & holdout
    expected = {(case["id"], arm) for case in cases.values() for arm in (
        plan["templates"] if case["split"] == "desenvolvimento"
        else report["holdout_selection"]["holdout_arms"]
    )}
    rows = report["cases"]
    assert len(rows) == len(expected) == 405
    assert {(row["id"], row["arm"]) for row in rows} == expected
    for row in rows:
        case, arm = cases[row["id"]], row["arm"]
        body = dict(plan["wire"], messages=[dict(role="user", content=prompt(plan, arm, case))])
        assert row["request_sha256"] == sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        raw = WORK / "brutos" / arm / f'{case["id"]}.json'
        assert row["response_sha256"] == digest(raw)
        assert row["status"] == "stop" and row["model"] in diag.DIAGNOSTIC_MODELS[diag.MODEL][:2]
        parsed = p.SinapiClassClassificationResult.model_validate_json(
            load(raw)["response"]["choices"][0]["message"]["content"]
        )
        observed = {item.codigo.strip().upper() for item in parsed.classes} & set(CLASSES)
        assert observed == set(row["classes"]) and row["expected"] == case["expected"]
        assert row["hit"] == bool(observed & set(case["expected"]))
    for name, value in plan["source_sha256"].items():
        assert digest(ROOT / name) == value, name
    assert report["historical_prompt_check"] == {"equal": 112}
    print("405 chamadas únicas da classificação verificadas, 112 prompts originais conferidos.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("command", choices=("prepare", "run", "summary", "verify"))
    cli.add_argument("--split", choices=("desenvolvimento", "reserva"))
    cli.add_argument("--arms", nargs="+", choices=tuple(TEMPLATES))
    cli.add_argument("--workers", type=int, default=8)
    args = cli.parse_args()
    os.chdir(ROOT)
    if args.command == "prepare":
        prepare()
    elif args.command == "run":
        if not args.split or not args.arms:
            cli.error("run exige --split e --arms")
        execute(args.split, args.arms, args.workers)
    elif args.command == "summary":
        summarize()
    else:
        verify()
