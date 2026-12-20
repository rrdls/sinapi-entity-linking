"""Extrai os resultados individuais e valida a identidade do acervo e do grafo."""
import gzip
import json
from collections import defaultdict
from hashlib import sha256
from itertools import product
from pathlib import Path
import sys

from rdflib import Dataset, Namespace, RDF, RDFS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCES = HERE.parent / "refinamento-pipeline-30-obras-20261128"
sys.path[:0] = [str(SOURCES), str(ROOT / "src")]
from apurar_independente import REGISTER, checked, load_services, read, marked_target, audit_corpus_separation
from etapas import inspect_routes
from evaluation_kg.benchmark_artifacts import current_result, digest_file
from evaluation_kg.evaluator import evaluate_single
from evaluation_kg.service_decisions import _decision

CAMPAIGN = ROOT / "dados-locais/campanha-costlink-corrigida"
WORK = ROOT / "dados-locais/apuracao-integrada-campanha-definitiva"
MODELS = ("gemini", "nano", "qwen", "inkling")
ARMS = ("chain-kg", "hybrid", "dense", "sparse")
LIMITS = (5, 10, 15, 20, 25)
TOKEN_FIELDS = ("input_tokens", "output_tokens", "reasoning_tokens", "total_tokens")
FIELDS = ("sinapi_class", "functional_group", "caderno", "component")
KG = Namespace("https://example.org/sinapi-kg/ontology/")


def location(model, arm, k):
    family = "chain-kg" if arm == "chain-kg" else "baseline"
    folder, = (CAMPAIGN/model/family/"results").glob(f"*-{arm}-k{k}")
    return folder


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def graph_data(stamp, classes):
    path = WORK / "grafo.nq"
    lines = sorted(line for line in path.read_bytes().splitlines() if line.strip())
    assert len(lines) == stamp["kg_snapshot_statements"]
    assert sha256(b"\n".join(lines) + b"\n").hexdigest() == stamp["kg_snapshot_sha256"]
    del lines
    dataset = Dataset()
    dataset.parse(path, format="nquads")
    graph = dataset.default_graph
    assert len(graph) == stamp["kg_snapshot_statements"]
    routes, multi_by_branch, catalogue = defaultdict(set), defaultdict(set), {}
    value_resources = set(graph.subjects(RDF.type, KG.ValorAtributo))
    for service in graph.subjects(RDF.type, KG.ServicoSinapi):
        code, = map(str, graph.objects(service, KG.codigoSinapi))
        cls = set(graph.objects(service, KG.classeSinapiCodigo))
        cls.update(label for item in graph.objects(service, KG.pertenceAClasseSinapi)
                   for label in graph.objects(item, KG.classeSinapiCodigo))
        class_codes = set(map(str, cls))
        if not class_codes.intersection(classes):
            continue
        descriptions = list(map(str, graph.objects(service, KG.descricao)))
        catalogue[code] = descriptions
        labels_by_predicate = defaultdict(set)
        for predicate, value in graph.predicate_objects(service):
            if value in value_resources:
                labels_by_predicate[predicate].update(str(l) for l in graph.objects(value, RDFS.label) if str(l).strip())
        multiple = any(len(labels) > 1 for labels in labels_by_predicate.values())
        books = {str(v) for src in graph.objects(service, KG.pertenceAoCaderno)
                 for v in graph.objects(src, KG.cadernoId)}
        groups = {str(v) for src in graph.objects(service, KG.pertenceAGrupoFuncional)
                  for v in graph.objects(src, KG.grupoFuncionalId)} or {None}
        components = set()
        for component in graph.objects(service, KG.COMPONENTE):
            original = set(map(str, graph.objects(component, RDFS.label)))
            if not original:
                continue
            normalized = {str(v) for src in graph.objects(component, KG.normalizadoComo)
                          for v in graph.objects(src, RDFS.label)}
            components.update(normalized or original)
        for cls_code, grp, book, comp in product(class_codes & classes, groups, books, components):
            routes[code].add((code, cls_code, grp, book, comp))
            if multiple:
                multi_by_branch[grp, book, comp].add(code)
                multi_by_branch[None, book, comp].add(code)
    assert len(catalogue) == 5535
    return routes, multi_by_branch, catalogue


def main():
    stamp = read(CAMPAIGN / "configuracao-nova.json")
    reg = read(REGISTER)
    assert digest_file(REGISTER) == stamp["input_register"]
    assert read(CAMPAIGN/"estado.json")["completa"]
    services = load_services(reg)
    entries = {x["chunk_id"]: x for work in reg["acervo"]["obras"].values()
        for group in work["origens"].values() for x in map(json.loads, checked(group["entradas"]).read_bytes().splitlines())}
    assert set(entries) == set(services)
    separation = audit_corpus_separation(reg)
    from consolidar import SOURCE
    development = {marked_target(row["chunk"]) for row in read(SOURCE)["rows"]} - {None}
    excluded = sorted(identifier for identifier,x in entries.items() if marked_target(x) in development)
    assert len(excluded) == 22
    cfg = reg["configuracao"]
    routes, multi_by_branch, catalogue = graph_data(stamp["graph"], set(cfg["classes"]))
    assert len(services) == 862 and set(cfg["modelos"]) == set(MODELS)
    save(WORK/"servicos.json", services)
    save(WORK/"entradas.json", entries)
    save(WORK/"catalogo_descricoes.json", catalogue)
    save(WORK/"separacao.json", separation | {"excluded": excluded})
    save(WORK/"rotas_catalogo.json", {key: sorted(vals,key=str) for key,vals in routes.items()})
    gold_routes = {i:set().union(*(routes[c] for c in s["codes"])) for i,s in services.items()}
    for model in MODELS:
        with gzip.open(WORK/f"{model}.jsonl.gz", "wt", encoding="utf-8", compresslevel=4) as out:
            for k, arm in product(LIMITS, ARMS):
                folder=location(model,arm,k)
                manifest, report = map(read,(folder/"manifest.json",folder/"report.json"))
                settings=manifest["settings"]
                assert settings["registro_sha256"]==stamp["input_register"] and settings["modelo"]==cfg["modelos"][model]
                assert settings["arm"]==arm and settings["candidate_k"]==k and manifest["final_top_k"]==1
                assert manifest["inputs"].keys()==services.keys()
                assert report["planned_queries"]==report["successful_queries"]==862 and report["missing_queries"]==report["execution_errors"]==0
                native={row["query_id"]:row for row in report["per_query"]}
                old_decisions={row["query_id"]:row["outcome"] for row in report["service_decisions"]["per_service"]}
                assert native.keys()==old_decisions.keys()==services.keys()
                for identifier, service in services.items():
                    path=folder/f"{identifier}.json"
                    entry=manifest["inputs"][identifier]
                    record=current_result(path, identifier, entry)
                    assert record and record["status"]=="success" and entry["gold_items"]==service["gold_items"]
                    assert record["input_origin"]==entry["input_origin"]==service["origin"] and record["source_project"]==service["project"]
                    if arm=="chain-kg":
                        assert record["kg_snapshot_sha256"]==stamp["graph"]["kg_snapshot_sha256"]
                    else:
                        assert record["collection_name"]==stamp["collection"]
                    outcome, selected = _decision(record)
                    if outcome=="answered":
                        outcome="correct" if selected in service["codes"] else "incorrect"
                    assert outcome==old_decisions[identifier]
                    items=record["pipeline_result"]
                    item=items[0] if items else {}
                    codes=[str(c.get("code",c.get("codigo_sinapi"))) for c in item.get("candidates",[])]
                    assert codes==native[identifier]["candidate_recall"]["candidate_codes"] and len(set(codes))==len(codes)<=k
                    rank=next((n for n,code in enumerate(codes,1) if code in service["codes"]),None)
                    assert bool(rank)==bool(native[identifier]["candidate_recall"]["hits"])
                    assert (outcome=="correct")==bool(native[identifier]["disambiguation"]["hits_at_1"])
                    assert outcome!="correct" or rank
                    usage=record["token_usage"]
                    calls=usage["calls"]
                    counted=[c for c in calls if c["has_usage"]]
                    totals={t:sum(c[t] for c in counted) for t in TOKEN_FIELDS} if counted else None
                    assert len(calls)==usage["call_count"] and len(counted)==usage["calls_with_usage"] and totals==usage["totals"]
                    row=dict(id=identifier,model=model,k=k,arm=arm,outcome=outcome,selected=[selected] if selected else [],
                        candidates=codes,first_acceptable_rank=rank,calls=len(calls),calls_with_usage=len(counted),
                        tokens=totals["total_tokens"] if totals else None, token_fields=totals,
                        result_path=str(path.relative_to(ROOT)),trace=record["trace"])
                    if arm=="chain-kg":
                        recalculated=evaluate_single(record)
                        metric=native[identifier]
                        fields=[f"{f}_hit" for f in FIELDS]+["extraction","extraction_component_top1","explicit_empty_gold_attributes"]
                        assert all(recalculated[key]==metric[key] for key in fields), (model,k,identifier)
                        row.update(inspect_routes(item,gold_routes[identifier],set(service["codes"]),bool(rank),outcome=="correct"))
                        row["intermediate"]={key:metric[key] for key in fields[:4]}
                        row["attributes"]=metric["extraction"]
                        row["attributes_top1"]=metric["extraction_component_top1"]
                        row["empty_gold_attributes"]=metric["explicit_empty_gold_attributes"]
                        row["calls_by_step"]=[(c["step"],c["total_tokens"]) for c in counted]
                        if k==15:
                            branches=[]
                            for b in item.get("component_branches") or []:
                                grp=b.get("grupo_funcional_id") if b.get("used_functional_group_filter") else None
                                key=(grp,b["caderno"],b["normalized_component"])
                                branches.append(dict(group=grp,book=key[1],component=key[2],codes=sorted(multi_by_branch.get(key,()))))
                            row["exposure"]=branches
                    out.write(json.dumps(row, ensure_ascii=False,separators=(",",":"))+"\n")
                print(model,k,arm,flush=True)


if __name__ == "__main__":
    main()
