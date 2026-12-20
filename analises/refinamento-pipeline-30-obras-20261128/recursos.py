"""Measure recorded resource attribution by method and stage in the historical runs."""
from collections import defaultdict
from itertools import product

import numpy as np

from estatisticas import load_rows
from reconciliar import HERE, previous, write_json


def distribution(values):
    if not values:
        return {"n": 0}
    percentile = np.quantile(values, (.5, .9, .95))
    return {"n": len(values), "sum": sum(values), "mean": sum(values)/len(values),
            "p50": float(percentile[0]), "p90": float(percentile[1]), "p95": float(percentile[2]),
            "min": min(values), "max": max(values)}


def measure():
    rows = {(v["model"],v["k"],v["arm"],v["id"]):v for v in load_rows(HERE/"avaliacoes.jsonl.gz")}
    routes = {(v["model"],v["k"],v["id"]):v for v in load_rows(HERE/"caminhos-por-servico.jsonl.gz")}
    keys = sorted(previous.read(HERE/"servicos.json"))
    output = {}
    for model, k, arm in product(previous.MODELS, previous.KS, previous.ARMS):
        condition = defaultdict(lambda: defaultdict(list))
        stage = defaultdict(lambda: defaultdict(list))
        directory = previous.locations(model,arm,k)[0]
        for identifier in keys:
            rec = rows[model,k,arm,identifier]
            route = routes.get((model,k,identifier)) if arm=="chain-kg" else None
            attrs = previous.read(directory/f"{identifier}.json")
            assert attrs["chunk_id"]==identifier and attrs["status"]=="success"
            token_usage = attrs.get("token_usage") or {}
            calls = token_usage.get("calls") or []
            total_calls = token_usage.get("call_count",len(calls))
            assert total_calls==len(calls)
            rated_calls = [call for call in calls if call["has_usage"]]
            assert len(rated_calls)==token_usage.get("calls_with_usage",len(rated_calls))
            tokens = (token_usage.get("totals") or {}).get("total_tokens")
            if rated_calls and isinstance(tokens,(float,int)):
                assert tokens==sum(call.get("total_tokens") or 0 for call in rated_calls)
            scopes = ["total",rec["outcome"]]
            if route and route["loss"]!="acerto":
                scopes.append("loss/"+route["loss"])
            for scope in scopes:
                these = condition[scope]
                these["calls"].append(total_calls)
                these["calls_with_usage"].append(len(rated_calls))
                if isinstance(attrs.get("elapsed_seconds"),(float,int)):
                    these["elapsed_seconds"].append(attrs["elapsed_seconds"])
                if rated_calls and isinstance(tokens,(float,int)):
                    these["total_tokens_with_reported_usage"].append(tokens)
            stages_by_service = defaultdict(list)
            for call in calls:
                stages_by_service[call["step"]].append(call)
            for name, local in stages_by_service.items():
                body = stage[name]
                body["calls_per_service_with_stage"].append(len(local))
                used = [c for c in local if c["has_usage"]]
                body["n_with_usage_calls"].append(len(used))
                if not used:
                    continue
                for field in ("input_tokens","output_tokens","reasoning_tokens","total_tokens"):
                    numbers = [c[field] for c in used if c.get(field) is not None]
                    if numbers:
                        body[field+"_per_service_with_usage"].append(sum(numbers))
        output[f"{model}/{k}/{arm}"] = {
            "by_outcome":{outcome:{metric:distribution(values) for metric,values in d.items()} for outcome,d in condition.items()},
            "stages":{name:{metric:distribution(values) for metric,values in d.items()} for name,d in stage.items()},
        }
        assert output[f"{model}/{k}/{arm}"]["by_outcome"]["total"]["calls"]["n"]==754
    write_json(HERE/"recursos.json",{
        "definition":"Chamadas e tokens atribuídos aos serviços nos registros de cada condição. Valores sem uso reportado têm denominador próprio. Os totais entre condições podem repetir requisições reutilizadas. O tempo por serviço registrado não é duração total de campanha.",
        "conditions":output})
    print(len(output),"condições com recursos atribuídos")


if __name__ == "__main__":
    measure()
