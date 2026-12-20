"""Reconcile the published, native and previously diagnosed 30-work campaign."""
from collections import Counter
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / "fechamento-dissertacao-20261127"
sys.path.insert(0, str(PREV))
import consolidar as previous
import estabilidade as published


def digest(content):
    return sha256(content).hexdigest()


def relative(path):
    return str(path.relative_to(previous.ROOT))


def extract_json(path, sources):
    raw = path.read_bytes()
    sources[relative(path)] = digest(raw)
    return json.loads(raw)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_rows(path, rows):
    data = "".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows)
    path.write_bytes(gzip.compress(data.encode(), mtime=0))


def unique_map(rows, field):
    result = {row[field]: row for row in rows}
    assert len(result) == len(rows), field
    return result


def load_receipt(name, sources):
    folder = PREV / "erros"
    path = folder / (name + ".json.gz")
    expected = previous.read(folder / "transporte.json")["files"][name + ".json"]
    compressed = path.read_bytes()
    raw = gzip.decompress(compressed)
    assert digest(compressed) == expected["gzip_sha256"]
    assert digest(raw) == expected["raw_sha256"]
    sources[relative(path)] = digest(compressed)
    return json.loads(raw)


def reconcile():
    source_hashes = {}
    corpus = extract_json(previous.SOURCE, source_hashes)
    input_sha = source_hashes[relative(previous.SOURCE)]
    rows = {row["chunk"]["chunk_id"]: row for row in corpus["rows"]}
    assert len(rows) == len(corpus["rows"]) == 754
    assert len({row["project"] for row in rows.values()}) == 30
    pending = set(corpus["gold_revision"]["unresolved_ids"])
    assert len(pending) == 9 and pending <= rows.keys()
    frozen = load_receipt("diagnostico-completo", source_hashes)
    error_ledger = load_receipt("erros-por-condicao", source_hashes)
    assert frozen["input_sha256"] == input_sha
    per_service = {}
    for key, row in rows.items():
        chunk = row["chunk"]
        gold, = row["gold"]["gold_items"]
        reference = [str(item["code"]) for item in gold["gold_disambiguation"]]
        assert reference and len(set(reference)) == len(reference)
        assert chunk["text_sha256"] == digest(chunk["text"].encode())
        per_service[key] = {
            "project": row["project"], "origin": chunk["input_origin"], "region": row["region"],
            "class": gold["gold_classification"]["classe_sinapi"], "gold_pending": key in pending,
            "gold_codes": reference, "gold_attribute_count": sum(v is not None for v in gold["gold_extraction"].values()),
            "word_count": len(re.findall(r"\w+", chunk["text"])),
            "input_sha256": chunk["text_sha256"],
        }
    history = {}
    stage_rows = []
    output = []
    for model in previous.MODELS:
        pub_sources = {}
        compact, summary = published.campaign(model, pub_sources)
        source_hashes.update({str(PREV.parent.relative_to(previous.ROOT) / Path(p)): h for p, h in pub_sources.items()})
        assert rows.keys() == compact.keys() and set(summary["unresolved_gold"]) == pending
        assert all(tuple(compact[i][col] for col in ("project", "origin", "region")) ==
                   tuple(per_service[i][col] for col in ("project", "origin", "region")) for i in rows)
        for k, arm in product(previous.KS, previous.ARMS):
            condition = f"{model}/{k}/{arm}"
            directory, _, model_directory = previous.locations(model, arm, k)
            campaign = extract_json(model_directory / "manifest.json", source_hashes)
            assert campaign["input_sha256"] == input_sha
            assert campaign["graphdb"]["kg_snapshot_sha256"] == frozen["catalogue_snapshot"]
            manifest = extract_json(directory / "manifest.json", source_hashes)
            report_path = directory / "report.json"
            report = extract_json(report_path, source_hashes)
            recorded = frozen["sources"][relative(directory)]
            assert recorded["report_sha256"] == source_hashes[relative(report_path)]
            assert recorded["manifest_sha256"] == source_hashes[relative(directory / "manifest.json")]
            assert manifest["final_top_k"] == 1 and manifest["inputs"].keys() == rows.keys()
            assert report["planned_queries"] == report["successful_queries"] == len(rows)
            assert report["missing_queries"] == report["execution_errors"] == 0
            native = unique_map(report["per_query"], "query_id")
            decisions = unique_map(report["service_decisions"]["per_service"], "query_id")
            previous_errors = unique_map(error_ledger[condition], "id")
            assert native.keys() == decisions.keys() == rows.keys()
            counts = Counter()
            for i in sorted(rows):
                v = native[i]
                saved = compact[i]["arms"][arm][str(k)]
                selected = [str(code) for code in v["final_code_quality"]["returned_codes"]]
                candidates = [str(code) for code in v["candidate_recall"]["candidate_codes"]]
                gold_codes = set(per_service[i]["gold_codes"])
                any_reference = any(code in gold_codes for code in candidates)
                assert v["status"] == saved["status"] == "success"
                assert selected == [str(code) for code in saved["selected"]]
                assert candidates == [str(code) for group in saved["candidates"] for code in group]
                assert any_reference == bool(v["candidate_recall"]["hits"]) == saved["any_gold_in_candidates"]
                outcome = decisions[i]["outcome"]
                correct = outcome == "correct"
                assert len(selected) <= 1 and correct == bool(gold_codes.intersection(selected)) == saved["correct"]
                assert ([str(decisions[i]["returned_code"])] if decisions[i]["returned_code"] is not None else []) == selected
                assert not correct or any_reference
                assert (i in previous_errors) == (not correct)
                if not correct:
                    prior = previous_errors[i]
                    assert prior["outcome"] == outcome and prior["available"] == any_reference
                rank = next((rank for rank, code in enumerate(candidates, 1) if code in gold_codes), None)
                counts[outcome] += 1
                counts["available"] += any_reference
                output.append({
                    "model": model, "k": k, "arm": arm, "id": i, "outcome": outcome,
                    "selected": selected, "candidates": candidates, "first_acceptable_rank": rank,
                    "previous_loss": previous_errors[i]["loss"] if not correct else None,
                })
                if arm == "chain-kg":
                    stage_rows.append({"model": model, "k": k, "id": i, "health": v["pipeline_health"],
                                       "attribute_basis": (v.get("extraction") or {}).get("attribute_basis"),
                                       "attribute_scores": (v.get("extraction") or {}).get("per_attribute"),
                                       "gold_coverage": v["gold_attribute_coverage"],
                                       **{name: v[name] for name in previous.STAGES}})
            prior_total = frozen["conditions"][condition]["total"]
            assert counts["correct"] == prior_total["correct"] and len(rows) - counts["available"] == prior_total["unavailable"]
            assert {k: n for k, n in counts.items() if k != "available"} == prior_total["decisions"]
            history[condition] = {"native_results": relative(directory), "outcomes": dict(counts), "n": len(rows)}
    assert len(history) == 80 and len(output) == 60320 and len(stage_rows) == 15080
    write_json(HERE / "servicos.json", per_service)
    write_rows(HERE / "avaliacoes.jsonl.gz", output)
    write_rows(HERE / "metricas-intermediarias.jsonl.gz", stage_rows)
    artifacts = ("servicos.json", "avaliacoes.jsonl.gz", "metricas-intermediarias.jsonl.gz")
    write_json(HERE / "reconciliacao.json", {
        "source_files_sha256": source_hashes, "input_sha256": input_sha,
        "catalogue_sha256": frozen["catalogue_snapshot"], "n_services": len(rows),
        "n_projects": 30, "records": len(output), "stage_records": len(stage_rows),
        "conditions": history, "artifacts_sha256": {name: digest((HERE / name).read_bytes()) for name in artifacts},
    })
    print(f"{len(history)} condições, {len(output)} avaliações, {len(stage_rows)} avaliações de etapas.")


if __name__ == "__main__":
    reconcile()
