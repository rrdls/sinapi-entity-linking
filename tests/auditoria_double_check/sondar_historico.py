"""Replay historical structured responses locally without adding diagnostics."""

from argparse import ArgumentParser
from collections import Counter
import csv
import gzip
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile

from chain_kg import pipeline as kg
from evaluation_kg.campaign_consumption import reported_tokens
from semantic_baseline import pipeline as baseline


def csv_zip(archive, name):
    with archive.open(name) as stream:
        return list(csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig")))


def identity(row):
    return tuple(row[key] for key in ("id", "modelo", "metodo", "k"))


def history(tag):
    evaluation = tag / "avaliacao"
    entries = {item["chunk_id"]: item for item in map(json.loads, (evaluation / "entradas.jsonl").open(encoding="utf-8"))}
    with gzip.open(evaluation / "apuracao/base-individual.csv.gz", "rt", encoding="utf-8-sig") as stream:
        records = list(csv.DictReader(stream))
    assert len(records) == len({identity(row) for row in records}) == 68960
    return entries, records


def read_json_lines(archive, name):
    with archive.open(name) as stream:
        return list(map(json.loads, stream))


def stage_schema(stage):
    return {
        "classification_sinapi_class": kg.SinapiClassClassificationResult,
        "functional_group_classification": kg.FunctionalGroupClassificationResult,
        "caderno_classification_by_functional_group": kg.CadernoClassificationResult,
        "component_resolution_by_caderno": kg.ClassComponentResolutionResult,
        "attribute_resolution": kg.AttributeResolutionResult,
        "global_disambiguation": kg._disambiguation_result_model(1),
        "llm_rerank": baseline._baseline_rerank_result_model(1),
    }.get(stage)


def replay(archive, sample):
    by_status = Counter()
    shapes = Counter()
    errors = []
    stages = Counter()
    nonidentical = Counter()
    for row in sample:
        schema = stage_schema(row["etapa"])
        if schema is None:
            continue
        payload = json.loads(archive.read(row["resposta"]))
        shapes[row["modelo"], ",".join(sorted(reported_tokens(payload.get("usage")))) or "sem_tokens"] += 1
        choices = payload.get("choices") or []
        if len(choices) != 1 or choices[0].get("finish_reason") != "stop":
            by_status["sem_conclusao_regular"] += 1
            continue
        try:
            original = json.loads(choices[0]["message"]["content"])
            assert "diagnostico" not in original
            parsed = schema.model_validate(original).model_dump(mode="json", exclude_unset=True)
        except (ValueError, TypeError, KeyError) as error:
            by_status["rejeitada_pelo_esquema_funcional"] += 1
            errors.append(dict(model=row["modelo"], stage=row["etapa"], error=type(error).__name__))
            continue
        stages[row["etapa"]] += 1
        by_status["interpretada"] += 1
        if original != parsed:
            nonidentical[row["etapa"]] += 1
        count = sum(value is None for value in original.values())
        for values in original.values():
            if isinstance(values, list):
                count += sum(field is None for entry in values if isinstance(entry, dict) for field in entry.values())
        by_status["com_nulos_explicitos"] += bool(count)
    return {
        "responses": len(sample), "statuses": dict(by_status), "stages": dict(stages),
        "token_shapes": [{"model": model, "fields": fields, "observations": n}
                         for (model, fields), n in sorted(shapes.items())],
        "raw_differs_after_functional_parsing": dict(nonidentical),
        "parse_errors": errors,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("tag", type=Path)
    parser.add_argument("supplement", type=Path)
    args = parser.parse_args()
    entries, matrix = history(args.tag)
    allowed = {record["id"] for record in matrix}
    with ZipFile(args.supplement) as archive:
        cases = {identity(row): row for row in csv_zip(archive, "inventario-casos.csv")}
        raw_links = csv_zip(archive, "vinculos-http.csv")
        linked = [row for row in raw_links if row["associado"].casefold() in {"true", "sim", "1"}
                  and row["resposta"] and identity(row) in cases and row["id"] in allowed]
        selected = {}
        for row in linked:
            case = cases[identity(row)]
            key = (row["modelo"], case["classe_sinapi_referencia"], case["origem_documental"], row["etapa"], case["desfecho"])
            weight = (int(case["n_candidatos"]), len(entries[row["id"]]["text"]), row["resposta"])
            if key not in selected or weight > selected[key][0]:
                selected[key] = (weight, row)
        compact = read_json_lines(archive, "artefatos/base-compacta-reproducao.jsonl")
        most_branches = max((row for row in compact if row["arm"] == "chain-kg"), key=lambda row: row["branch_count"])
        extra_ids = {most_branches["id"], max(linked, key=lambda row: len(entries[row["id"]]["text"]))["id"]}
        sample = {row["resposta"]: row for _, row in selected.values()}
        sample.update({row["resposta"]: row for row in linked if row["id"] in extra_ids})
        sampled_cases = [cases[identity(row)] for row in sample.values()]
        quantified = replay(archive, sample.values())
        classes = sorted({row["classe_sinapi_referencia"] for row in sampled_cases})
        origins = sorted({row["origem_documental"] for row in sampled_cases})
        result = {
            "matrix_records": len(matrix), "services": len(entries),
            "works": len({row["obra"] for row in matrix}), "supplement_conditions": len(cases),
            "sample_classes": classes, "sample_origins": origins,
            "sample_models": sorted({row["modelo"] for row in sampled_cases}),
            "sample_outcomes": dict(Counter(row["desfecho"] for row in sampled_cases)),
            "sample_methods": sorted({row["metodo"] for row in sampled_cases}),
            "longest_input_words": max(len(re.findall(r"\w+", entries[row["id"]]["text"])) for row in sampled_cases),
            "longest_candidate_list": max(int(row["n_candidatos"]) for row in sampled_cases),
            "max_branches_in_supplement": most_branches["branch_count"],
            "largest_branch_case_in_sample": most_branches["id"] in {row["id"] for row in sampled_cases},
            "ambiguous_links_excluded": sum(row["situacao_vinculo"] == "ambiguo_texto_e_saida" for row in raw_links),
        } | quantified
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
