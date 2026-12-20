"""Replay routing stages with upstream gold only, without changing the pipeline."""
import argparse
from collections import Counter, defaultdict
from functools import cache
import json
from pathlib import Path
import random
from unittest.mock import patch

import httpx
from langchain_openai import ChatOpenAI

import experimento as exp
import mini_sensibilidade as wire
import testar_pipeline as pilot
from chain_kg import stage_diagnostics as diag

MODEL = diag.DIAGNOSTIC_MODELS[wire.MODEL][0]
HERE = exp.HERE
WORK = exp.WORK / "etapas-isoladas-mini"
PROMPTS = {
    "class": (
        "SINAPI_CLASSIFICATION_PROMPT",
        "Identifique a ação técnica prescrita e o objeto a que se aplica antes de comparar as classes. "
        "Separe o serviço-alvo de sistemas, materiais e objetos apenas mencionados como contexto.",
    ),
    "group": (
        "FUNCTIONAL_GROUP_CLASSIFICATION_PROMPT",
        "Compare a função do serviço-alvo com duas ou mais famílias do catálogo quando forem plausíveis. "
        "Distinga a execução de um conjunto da execução de uma de suas partes. "
        "Use títulos e contexto para localizar a aplicação do item quando o corpo não a informar.",
    ),
    "caderno": (
        "CADERNO_CLASSIFICATION_PROMPT",
        "Quando a mesma família técnica estiver presente em diferentes cadernos, compare suas aplicações. "
        "Use o título ou a seção para interpretar a aplicação que o corpo deixa implícita. "
        "Na ausência de evidência que diferencie as aplicações, mantenha todos os cadernos compatíveis.",
    ),
    "component": (
        "CLASS_COMPONENT_RESOLUTION_PROMPT",
        "Identifique o que é fornecido, instalado, executado ou tratado no serviço-alvo. "
        "Compare candidatos pelo que cada um representa como serviço completo. "
        "A presença de uma peça no texto ou em um exemplo é insuficiente se ela só integra o objeto principal. "
        "Se o alvo prescreve o conjunto e seus elementos, considere candidatos que representem o conjunto.",
    ),
}
TARGETS = {"class": "classe", "group": "grupo", "caderno": "caderno", "component": "componente"}
OUTPUTS = {"class": "classes", "group": "groups", "caderno": "items", "component": "component_candidates"}


def sample(source, report, targets):
    rng = random.Random(exp.SEED)
    projects = sorted({row["project"] for row in report.values()})

    def imbalance(reserve):
        return sum(abs(sum(report[key]["project"] in reserve for key in ids) - len(ids) * 0.4)
                   for ids in targets.values())

    reserve = min((set(rng.sample(projects, 12)) for _ in range(2000)), key=imbalance)
    controls = []
    for project in projects:
        rows = sorted(key for key, row in report.items()
                      if row["project"] == project and row["outcome"] == "correct")
        assert rows, project
        rng.shuffle(rows)
        controls.append(rows[0])
        complementary = next((key for key in rows[1:]
                              if report[key]["origin"] != report[rows[0]]["origin"]), None)
        if complementary:
            controls.append(complementary)
    for stage, target in targets.items():
        for key in sorted(set(controls) | set(target)):
            yield {
                "stage": stage, "id": key, "project": report[key]["project"],
                "origin": report[key]["origin"], "stratum": "erro" if key in target else "controle",
                "split": "reserva" if report[key]["project"] in reserve else "desenvolvimento",
                "text_sha256": source[key]["chunk"]["text_sha256"],
            }


def prepare():
    assert not (WORK / "manifesto.json").exists()
    source = {entry["chunk"]["chunk_id"]: entry for entry in exp.load(exp.INPUT)["rows"]}
    report = {row["id"]: row for row in exp.load(wire.chain.REPORT)["cases"]}
    previous = exp.load(exp.WORK / "diagnostico-offline-41-incorretos-mini.json")
    targets = {stage: {row["id"] for row in previous["cases"][label]} for stage, label in TARGETS.items()}
    assert len(source) == 754 and sum(map(len, targets.values())) == 27
    assert all(report[key]["outcome"] == "incorrect" for ids in targets.values() for key in ids)
    store = exp.p.build_store(kg_backend="local", kg_path=exp.KG)
    pilot.index_search(store)
    cases, captured = list(sample(source, report, targets)), []
    requests = {"desenvolvimento": {}, "reserva": {}}

    def capture(request):
        assert request.method == "POST" and request.url.path == "/v1/chat/completions"
        captured.append(json.loads(request.content))
        response = {"id": "offline", "object": "chat.completion", "created": 1, "model": MODEL,
                    "choices": [{"index": 0, "finish_reason": "stop", "message": {
                        "role": "assistant", "content": json.dumps({OUTPUTS[case["stage"]]: []})}}]}
        return httpx.Response(200, json=response)

    def local_model(model_key, **opts):
        assert model_key == diag.MODEL and opts["reasoning_effort"] == "medium"
        return ChatOpenAI(model=MODEL, api_key="offline-capture", reasoning_effort="medium",
                          max_tokens=pilot.OUTPUT_LIMIT, service_tier="default", max_retries=0,
                          http_client=client)

    with (httpx.Client(transport=httpx.MockTransport(capture)) as client,
          patch.object(exp.p, "get_llm", side_effect=local_model),
          patch.object(exp.p, "_component_catalog_context", cache(exp.p._component_catalog_context))):
        for case in cases:
            stage = case["stage"]
            entry = source[case["id"]]
            chunk = entry["chunk"]
            assert exp.sha256(chunk["text"].encode()).hexdigest() == chunk["text_sha256"]
            gold, = entry["gold"]["gold_items"]
            prefix = diag.gold_prefix(stage, gold)
            text = chunk["text"].strip()
            with exp.focused_service_input(text):
                diag.native_stage(stage, text, prefix, store=store, allowed_classes=exp.CLASSES)
            original, = captured
            captured.clear()
            assert original["model"] == MODEL and original["reasoning_effort"] == "medium"
            assert original["max_completion_tokens"] == pilot.OUTPUT_LIMIT
            key, rule = PROMPTS[stage]
            template = getattr(exp.p, key)
            anchor = "REGRAS DE SELEÇÃO\n" if stage == "component" else "REGRAS\n"
            assert template.count(anchor) == 1
            assert original["messages"][0]["content"].count(anchor) == 1
            changed = insert_rule(original, anchor, rule)
            for arm, body in (("original", original), ("orientacao", changed)):
                name = f"{stage}--{case['id']}--{arm}--{wire.wire_digest(body)}"
                requests[case["split"]][name] = body
                case[arm] = name
            case["prefix"] = prefix
            classification = gold["gold_classification"]
            if stage == "class":
                assert classification["classe_sinapi"] in exp.CLASSES, case["id"]
            if stage == "group":
                groups = exp.p._functional_groups_for_classes(store, [prefix["classe_sinapi"]])
                case["entries"] = [
                    {key: group.get(key) for key in ("classe", "grupo_funcional_id", "grupo_funcional_label")}
                    for group in groups
                ]
                assert classification["grupo_funcional_id"] in {
                    group["grupo_funcional_id"] for group in groups}, case["id"]
            if stage in ("caderno", "component"):
                groups = diag.gold_groups(store, prefix)
                if stage == "caderno":
                    entries = exp.p._caderno_entries_for_functional_groups(store, groups)
                    assert classification["caderno"] in {entry["caderno"] for entry in entries}, case["id"]
                else:
                    entries = [entry for entry in exp.p._component_entries_for_functional_groups(store, groups)
                               if entry["caderno"] == prefix["caderno"]]
                    assert set(classification["componente_normalizado"]) <= {
                        entry["componente"] for entry in entries}, case["id"]
                case["entries"] = [{key: entry[key] for key in ("caderno", "classe", "componente",
                                    "grupo_funcional_id", "grupo_funcional_label") if key in entry}
                                   for entry in entries]
            case["gold_classification"] = gold["gold_classification"]
    for split, entries in requests.items():
        diag.save(WORK / split / "plano.json", {"requests": entries})
        print(split, len(entries), dict(Counter(f"{r['stage']}/{r['stratum']}" for r in cases
                                                  if r["split"] == split)), flush=True)
    diag.save(WORK / "manifesto.json", {"cases": cases, "prompts": PROMPTS,
                                       "kg_sha256": exp.digest(exp.KG), "input_sha256": exp.digest(exp.INPUT)})


def insert_rule(original, anchor, rule):
    # Keep schema, catalogue and input from the original native request.
    changed = json.loads(json.dumps(original))
    text = original["messages"][0]["content"]
    assert text.count(anchor) == 1
    changed["messages"][0]["content"] = text.replace(anchor, anchor + rule + "\n", 1)
    assert changed["messages"][0]["content"].replace(anchor + rule + "\n", anchor, 1) == text
    return changed


def prepare_second_cycle(rule_path):
    cases = exp.load(WORK / "manifesto.json")["cases"]
    rules = exp.load(rule_path)
    assert rules.keys() == PROMPTS.keys()
    store = exp.p.build_store(kg_backend="local", kg_path=exp.KG)
    assert exp.digest(exp.KG) == exp.load(WORK / "manifesto.json")["kg_sha256"]
    families = defaultdict(set)
    for group in store.list_functional_groups():
        if group.get("grupo_funcional_label"):
            families[group["classe"]].add(group["grupo_funcional_label"].strip())
    class_definitions = store.list_sinapi_classes()
    diag.save(WORK / "ciclo-2-proveniencia.json", {
        "rules": rules,
        "rules_sha256": exp.digest(rule_path),
        "class_families": {code: sorted(families[code]) for code in exp.CLASSES},
    })
    for split in ("desenvolvimento", "reserva"):
        destination = WORK / f"ciclo-2-{split}"
        requests = exp.load(WORK / split / "plano.json")["requests"]
        revised, names = {}, {}
        for case in cases:
            if case["split"] != split:
                continue
            stage = case["stage"]
            anchor = "REGRAS DE SELEÇÃO\n" if stage == "component" else "REGRAS\n"
            body = insert_rule(requests[case["original"]], anchor, rules[stage])
            if stage == "class":
                message = body["messages"][0]
                context, label, text = message["content"].partition("\nTexto do chunk:\n")
                assert label
                for code in exp.CLASSES:
                    definition = class_definitions[code]
                    assert definition in context and families[code], code
                    inventory = ", ".join(sorted(families[code]))
                    context = context.replace(definition, f"{definition}\n  Famílias do catálogo: {inventory}.", 1)
                message["content"] = context + label + text
            assert body != requests[case["orientacao"]], case["id"]
            name = f"{stage}--{case['id']}--revisao--{wire.wire_digest(body)}"
            revised[name] = body
            names[case["original"]] = name
        for filename, expected in (("plano.json", {"requests": revised}), ("referencias.json", names)):
            path = destination / filename
            if path.exists():
                assert exp.load(path) == expected, path
            else:
                diag.save(path, expected)


def summarize():
    cases = exp.load(WORK / "manifesto.json")["cases"]
    revised = {}
    for split in ("desenvolvimento", "reserva"):
        references = WORK / f"ciclo-2-{split}" / "referencias.json"
        if references.exists():
            revised.update(exp.load(references))
    rows = []
    for case in cases:
        stage = case["stage"]
        measures = {}
        sources = {arm: (case["split"], case[arm]) for arm in ("original", "orientacao")}
        if case["original"] in revised:
            sources["revisao"] = (f"ciclo-2-{case['split']}", revised[case["original"]])
        for arm, (folder, name) in sources.items():
            path = WORK / folder / "respostas" / f"{name}.json"
            if not path.exists():
                continue
            response = exp.load(path)
            assert name.endswith(response["request_sha256"]), path
            payload = response["response"]
            assert payload["model"] == wire.SNAPSHOT, path
            choice, = payload["choices"]
            assert choice["finish_reason"] == "stop" and not choice["message"].get("refusal"), path
            result = json.loads(choice["message"]["content"])
            if stage == "class":
                native = exp.p.SinapiClassClassificationResult.model_validate(result)
                result = exp.p._filter_sinapi_class_result(native, allowed_codes=set(exp.CLASSES)).model_dump()
            if stage == "group":
                native = exp.p.FunctionalGroupClassificationResult.model_validate(result)
                result = exp.p._merge_functional_group_results(native, allowed_groups=case["entries"]).model_dump()
            if stage == "component":
                result["selected"] = diag.normalize_components(result["component_candidates"], case["entries"])
            if stage == "caderno":
                native = exp.p.CadernoClassificationResult.model_validate(result)
                result = exp.p._filter_caderno_result_by_entries(native, allowed_entries=case["entries"]).model_dump()
            measures[arm] = dict(metrics=diag.score(stage, case, result), output=result,
                                 usage=payload["usage"], request_sha256=response["request_sha256"],
                                 response_file_sha256=exp.digest(path))
        if measures:
            rows.append(dict(case, measures=measures))
    counts = {}
    for arm in ("orientacao", "revisao"):
        for stage in PROMPTS:
            for split in ("desenvolvimento", "reserva"):
                for stratum in ("erro", "controle"):
                    selected = [r for r in rows if (r["stage"], r["split"], r["stratum"]) == (stage, split, stratum)
                                and {"original", arm} <= r["measures"].keys()]
                    pairs = Counter((r["measures"]["original"]["metrics"]["hit"],
                                     r["measures"][arm]["metrics"]["hit"]) for r in selected)
                    counts[f"{arm}/{stage}/{split}/{stratum}"] = dict(
                        paired=len(selected), both_correct=pairs[True, True], fixed=pairs[False, True],
                        regressed=pairs[True, False], both_wrong=pairs[False, False],
                        exact_original=sum(r["measures"]["original"]["metrics"]["exact"] for r in selected),
                        exact_variant=sum(r["measures"][arm]["metrics"]["exact"] for r in selected),
                        extra_original=sum(len(r["measures"]["original"]["metrics"]["extra"]) for r in selected),
                        extra_variant=sum(len(r["measures"][arm]["metrics"]["extra"]) for r in selected),
                    )
    result = {"planned_pairs_per_variant": len(cases), "counts": counts, "cases": rows}
    diag.save(WORK / "resultado.json", result)
    print(json.dumps(counts, ensure_ascii=False, indent=2))
    return result


def receipt():
    result = summarize()
    expected = result["planned_pairs_per_variant"]
    assert len(result["cases"]) == expected
    assert all(r["measures"].keys() == {"original", "orientacao", "revisao"} for r in result["cases"])
    manifest = exp.load(WORK / "manifesto.json")
    assert manifest["kg_sha256"] == exp.digest(exp.KG)
    assert manifest["input_sha256"] == exp.digest(exp.INPUT)
    historical = {r["id"]: r for r in exp.load(wire.chain.REPORT)["cases"]}
    paths = wire.chain_paths(historical)
    steps = {
        "class": "classification_sinapi_class",
        "group": "functional_group_classification",
        "caderno": "caderno_classification_by_functional_group",
        "component": "component_resolution_by_caderno",
    }
    plans = {split: exp.load(WORK / split / "plano.json")["requests"]
             for split in ("desenvolvimento", "reserva")}
    raw_usage, parity = Counter(), Counter()
    per_case = []
    for case in result["cases"]:
        stage = case["stage"]
        history_path = paths[case["id"]]
        _, prior, _ = wire.original_wire(history_path.parent, steps[stage], exp.load(history_path))
        assert prior is not None
        body = plans[case["split"]][case["original"]]
        changed = sorted(key for key in body.keys() | prior.keys() if body.get(key) != prior.get(key))
        assert not set(changed) - {"messages"}, (case["id"], changed)
        original_comparison = "exato" if not changed else "catalogo_condicionado"
        parity[(stage, original_comparison)] += 1
        evidence = {key: case[key] for key in ("stage", "id", "project", "origin", "stratum", "split", "prefix")}
        evidence["previous_outcome"] = historical[case["id"]]["outcome"]
        evidence["archived_original_request_comparison"] = original_comparison
        evidence["results"] = {}
        for arm, measure in case["measures"].items():
            usage = measure["usage"]
            raw_usage["prompt"] += usage["prompt_tokens"]
            raw_usage["cached"] += (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
            raw_usage["completion"] += usage["completion_tokens"]
            output = measure["output"]["selected" if stage == "component" else OUTPUTS[stage]]
            evidence["results"][arm] = dict(measure["metrics"], empty=not output,
                                            request_sha256=measure["request_sha256"],
                                            response_file_sha256=measure["response_file_sha256"])
        per_case.append(evidence)
    pricing = diag.DIAGNOSTIC_MODELS[wire.MODEL][2]
    estimated_cost = ((raw_usage["prompt"] - raw_usage["cached"]) * pricing[0]
                      + raw_usage["cached"] * pricing[1] + raw_usage["completion"] * pricing[2])
    classes = Counter(row["gold_classification"]["classe_sinapi"] for row in result["cases"]
                      if row["stage"] == "class" and row["stratum"] == "controle")
    screening = {}
    for arm in ("orientacao", "revisao"):
        for stage in PROMPTS:
            slices = {
                f"{split}/{stratum}": result["counts"][f"{arm}/{stage}/{split}/{stratum}"]
                for split in ("desenvolvimento", "reserva") for stratum in ("erro", "controle")
            }
            saldo = {split: slices[f"{split}/erro"]["fixed"] - slices[f"{split}/erro"]["regressed"]
                     for split in ("desenvolvimento", "reserva")}
            losses = sum(slices[f"{split}/controle"]["regressed"] for split in saldo)
            screening[f"{arm}/{stage}"] = {
                "historical_error_net_by_split": saldo,
                "control_regressions": losses,
                "passes_net_and_regression_criteria": all(net > 0 for net in saldo.values()) and losses == 0,
            }
    output = {
        "snapshot": wire.SNAPSHOT,
        "reasoning_effort": "medium",
        "output_limit": pilot.OUTPUT_LIMIT,
        "source_files_sha256": body_provenance(),
        "kg_sha256": manifest["kg_sha256"],
        "input_sha256": manifest["input_sha256"],
        "comparison_file_sha256": exp.digest(wire.chain.REPORT),
        "manifest_sha256": exp.digest(WORK / "manifesto.json"),
        "script_sha256": exp.digest(Path(__file__)),
        "successful_calls": expected * 3,
        "cases_per_variant": expected,
        "token_usage": raw_usage,
        "estimated_usd": round(estimated_cost, 6),
        "archived_original_request_comparison": {f"{stage}/{kind}": n for (stage, kind), n in parity.items()},
        "control_classes": classes,
        "cycle_1": PROMPTS,
        "cycle_2": exp.load(WORK / "ciclo-2-proveniencia.json"),
        "evaluation_rules": exp.load(HERE / "criterios-etapas-isoladas.json"),
        "evaluation_rules_sha256": exp.digest(HERE / "criterios-etapas-isoladas.json"),
        "comparisons": result["counts"],
        "screening": screening,
        "production_change": "none",
        "cases": per_case,
    }
    diag.save(HERE / "resultado-etapas-isoladas-mini.json", output)


def body_provenance():
    return {str(path.relative_to(exp.ROOT)): exp.digest(path)
            for path in (exp.ROOT / "src/chain_kg/pipeline.py", exp.ROOT / "src/chain_kg/stage_diagnostics.py",
                         exp.ROOT / "src/disambiguation_prompt_common.py")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preparar", "desenvolvimento", "reserva", "resumir",
                                           "preparar-ciclo-2", "ciclo-2-desenvolvimento", "ciclo-2-reserva", "recibo"))
    parser.add_argument("--rules", type=Path)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    if args.action == "preparar":
        prepare()
    elif args.action == "preparar-ciclo-2":
        prepare_second_cycle(args.rules or HERE / "etapas-isoladas-ciclo-2.json")
    elif args.action == "recibo":
        receipt()
    elif args.action == "resumir":
        summarize()
    else:
        with patch.object(wire, "WORK", WORK):
            wire.execute(args.action, args.workers)
