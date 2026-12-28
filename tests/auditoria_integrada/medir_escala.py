"""Measure full-size synthetic aggregation and integrity of existing simulated records."""

import csv
import json
from itertools import product
from pathlib import Path
import resource
import sys
from time import perf_counter

from test_diagnosticos_e_metricas import load_aggregation
from evaluation_kg.benchmark_artifacts import current_result
from evaluation_kg.campaign_consumption import usage_detail
from evaluation_kg.campaign_integrity import receipt_inventory


def aggregate_scale(folder):
    started = perf_counter()
    module = load_aggregation()
    services = {f"s-{i:04}": {"project": f"obra-{i % 30:02}", "origin": ("memorial", "quantitativos")[i % 2],
                              "sinapi_class": f"c-{i % 11}", "codes": ["A"]} for i in range(862)}
    entries = {key: {"text": f"Serviço sintético {key}"} for key in services}
    matrix = {}
    for model, k, arm in product(("gemini", "inkling", "nano", "qwen"), (5, 10, 15, 20, 25),
                                 ("chain-kg", "hybrid", "dense", "sparse")):
        cells = {}
        for i, identifier in enumerate(services):
            category = i % 4
            outcome = ("correct", "incorrect", "empty", "empty")[category]
            row = dict(
                id=identifier, candidates=["A", "B"] if category < 3 else [],
                first_acceptable_rank=1 if category < 3 else None,
                selected=["A" if category == 0 else "B"] if category < 2 else [],
                outcome=outcome, calls=int(category != 3),
                calls_by_step=[("decision", 35)] if category < 2 else [],
                reason_empty=("selecao_vazia" if category == 2 else "sem_candidatos") if category >= 2 else None,
                trace_path=f"{identifier}.json",
            )
            telemetry = ({"input_tokens": 30, "output_tokens": 5, "reasoning_tokens": 3, "total_tokens": 35}
                         if category < 2 else {"input_tokens": 30})
            row.update(usage_detail([("decision", telemetry)] if category != 3 else []))
            if arm == "chain-kg":
                viable = category < 3
                loss = {0: "acerto", 1: "decisão final", 2: "decisão final", 3: "componente"}[category]
                row.update(loss=loss, classes=["INHI"], groups=["G"], books=["B"], branch_count=int(viable),
                           route_sizes=[1, 1, 1, 1, int(viable)], exposure=[], empty_gold_attributes=True,
                           intermediate={f"{key}_hit": {"hits": 1}
                                         for key in ("sinapi_class", "functional_group", "caderno", "component")},
                           attributes={"fp": 0}, attributes_top1={"evaluated": False}, gold_attribute_coverage="explicit_empty")
            cells[identifier] = row
        matrix[model, k, arm] = cells
    initialized = perf_counter()
    folder.mkdir()
    counts = module.aggregate(matrix, services, entries, folder)
    assert counts == {"records": 68_960, "conditions": 80, "correct": 17_280}
    with (folder / "matriz-80.csv").open(encoding="utf-8-sig") as stream:
        summaries = list(csv.DictReader(stream))
    for cell in summaries:
        assert int(cell["chamadas_atribuidas"]) == 647
        assert float(cell["chamadas_media_por_servico_planejado"]) == 647/862
        assert int(cell["n_sem_chamada"]) == 215
        assert int(cell["chamadas_com_uso_parcial"]) == 215
        assert int(cell["total_tokens_chamadas_informadas"]) == 432
        assert int(cell["total_tokens_total"]) == 21_570 and int(cell["total_tokens_soma_observada"]) == 15_120
        assert cell["total_tokens_total_cobertura_integral"] == ""
    return counts | {
        "fixture_and_import_seconds": initialized - started,
        "aggregation_seconds": perf_counter() - initialized,
        "output_csv_bytes": sum(p.stat().st_size for p in folder.rglob("*.csv")),
        "peak_rss_kib_process": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }


def validate_existing(fixture):
    started = perf_counter()
    records = sorted(fixture.glob("*/*/results/*/servico-integracao-sintetico.json"))
    attempts = {}
    for path in records:
        plan = json.loads((path.parent / "manifest.json").read_text())["inputs"]["servico-integracao-sintetico"]
        out = {}
        row = current_result(path, "servico-integracao-sintetico", plan, evidence_out=out)
        assert row and row["status"] == "success"
        attempts.update(out["attempts"])
    campaign_id = json.loads((fixture / "configuracao-nova.json").read_text())["campaign_id"]
    ledger = list(receipt_inventory(fixture, campaign_id, attempts))
    expected = [True for _ in range(100)]
    assert len(records) == 80 and [item[2] for item in ledger] == expected
    sizes = {"http_bytes": 0, "trace_bytes": 0, "result_bytes": 0, "audit_bytes": 0}
    for f in fixture.rglob("*"):
        if not f.is_file():
            continue
        parts = f.relative_to(fixture).parts
        for name, token in (("http_bytes", "http"), ("trace_bytes", "traces"), ("result_bytes", "results"),
                            ("audit_bytes", "retrieval-audit")):
            if token in parts:
                sizes[name] += f.stat().st_size
    return {"fixture_records": len(records), "fixture_attempts": len(ledger),
            "integrity_and_size_seconds": perf_counter() - started, **sizes}


if __name__ == "__main__":
    original, out = map(Path, sys.argv[1:])
    results = {"fixture_integrity": validate_existing(original), "aggregate_80_68960": aggregate_scale(out)}
    print(json.dumps(results, ensure_ascii=False, indent=2))
