"""Offline inspection of a SINAPI code in recorded retrieval operations."""

from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path

from rdflib import Dataset, Namespace, RDFS


KG = Namespace("https://example.org/sinapi-kg/ontology/")


def read_object(root, reference):
    data = gzip.decompress((root / reference["path"]).read_bytes())
    if sha256(data).hexdigest() != reference["sha256"] or len(data) != reference["bytes"]:
        raise ValueError(f"Objeto divergente: {reference['path']}")
    return data


def graph_associations(root, digest, code):
    """Later inspection of the observed dataset, separate from the live queries."""
    descriptor = {"path": f"objects/{digest[:2]}/{digest}.gz", "sha256": digest}
    data = gzip.decompress((root / descriptor["path"]).read_bytes())
    descriptor["bytes"] = len(data)
    if sha256(data).hexdigest() != digest:
        raise ValueError("Snapshot de grafo divergente")
    graph = Dataset(default_union=True)
    graph.parse(data=data, format="nquads")
    services = {subject for subject, value in graph.subject_objects(KG.codigoSinapi) if str(value) == code}

    def entity(resource):
        return {"uri": str(resource), "labels": sorted({str(x) for x in graph.objects(resource, RDFS.label)})}

    return {
        "snapshot": descriptor, "origin": "analise_posterior_do_snapshot", "found": bool(services),
        "services": [{
            "uri": str(service),
            "classes": [entity(item) | {"codes": sorted({str(x) for x in graph.objects(item, KG.classeSinapiCodigo)})}
                        for item in sorted(set(graph.objects(service, KG.pertenceAClasseSinapi)))],
            "class_codes": sorted({str(x) for x in graph.objects(service, KG.classeSinapiCodigo)}),
            "notebooks": [entity(item) | {"ids": sorted({str(x) for x in graph.objects(item, KG.cadernoId)})}
                          for item in sorted(set(graph.objects(service, KG.pertenceAoCaderno)))],
            "functional_groups": [entity(item) | {"ids": sorted({str(x) for x in graph.objects(item, KG.grupoFuncionalId)})}
                                  for item in sorted(set(graph.objects(service, KG.pertenceAGrupoFuncional)))],
            "components": [entity(item) | {"normalized": [entity(n) for n in sorted(set(graph.objects(item, KG.normalizadoComo)))]}
                           for item in sorted(set(graph.objects(service, KG.COMPONENTE)))],
        } for service in sorted(services)],
    }


def inspect_run(root, run_id, code):
    with gzip.open(root / "runs" / f"{run_id}.jsonl.gz", "rt", encoding="utf-8") as source:
        events = [json.loads(line) for line in source]
    if not events or events[0]["type"] != "run" or events[-1]["type"] != "end":
        raise ValueError("Diário truncado ou inválido")
    wanted = set()
    observed = []
    for event in events:
        if event["type"] != "candidate_search" or not event.get("materialized"):
            continue
        candidates = json.loads(read_object(root, event["materialized"]))
        if len(candidates) != len(event["occurrence_order"]):
            raise ValueError("Lista de ocorrências incompatível com o resultado")
        for candidate, occurrence in zip(candidates, event["occurrence_order"], strict=True):
            if candidate["codigo_sinapi"] == code:
                wanted.add(occurrence)
                observed.append({
                    "scope": event["scope"], "query_id": event["query_id"], "occurrence": occurrence,
                    "candidate": candidate, "before_query_program_limit": event["before_limit"].index(occurrence),
                    "passed_query_program_limit": occurrence in event["retained"],
                })

    def positions(ids):
        return [{"occurrence": item, "position": pos} for pos, item in enumerate(ids) if item in wanted]

    checks = []
    for event in events:
        if event["type"] not in {"candidate_cut", "final_model_candidates"}:
            continue
        if event["type"] == "final_model_candidates":
            checks.append({"scope": event["scope"], "type": event["type"],
                           "positions": positions(event["occurrences"])})
        else:
            if not wanted.intersection(event["input_occurrences"]):
                continue
            checks.append({
                "scope": event["scope"], "type": event["type"], "level": event["level"],
                "branch_id": event.get("branch_id"), "limit": event["limit"],
                "input": positions(event["input_occurrences"]),
                "before_limit": positions(event["before_limit"]),
                "retained": positions(event["retained"]),
                "deduplication": [row for row in event["deduplication"] if row["occurrence"] in wanted],
                "attribute_checks": [row for row in event.get("attribute_checks", []) if row["occurrence"] in wanted],
            })
    queries = []
    for event in events:
        if event["type"] != "sparql_query" or event["scope"].get("purpose") != "search_services":
            continue
        data = event.get("response")
        rows = None
        if event["status"] != "failed" and data:
            payload = json.loads(read_object(root, data))
            rows = [i for i, row in enumerate(payload.get("results", {}).get("bindings", []))
                    if row.get("code", {}).get("value") == code]
        queries.append({"id": event["id"], "scope": event["scope"], "status": event["status"],
                        "observed_row_positions": rows})
    return {
        "metadata": events[0], "execution": events[-1], "search_queries": queries, "occurrences": observed,
        "program_checks": checks,
        "branches": [event for event in events if event["type"] in {"branch_formed", "branch_retrieval"}],
        "model_calls": [event for event in events if event["type"] in {"linked_model_call", "stage_not_executed"}],
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("code")
    parser.add_argument("runs", nargs="+")
    parser.add_argument("--snapshot-sha256")
    args = parser.parse_args()
    result = {"code": args.code, "runs": [inspect_run(args.root, run, args.code) for run in args.runs]}
    if args.snapshot_sha256:
        result["graph"] = graph_associations(args.root, args.snapshot_sha256, args.code)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
