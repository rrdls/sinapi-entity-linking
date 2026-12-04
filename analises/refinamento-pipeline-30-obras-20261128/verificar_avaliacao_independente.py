"""Recalculate the independent results from the versioned tables and predictions."""
from collections import defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path

from estatisticas import load_rows, pair, summarize


HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "dados-avaliacao-independente"
RECEIPT = HERE / "APURACAO-AVALIACAO-INDEPENDENTE.json"


def data(name):
    return json.loads(gzip.decompress((ARCHIVE / (name + ".gz")).read_bytes()))


def verify_receipt():
    root = HERE.parents[1]
    receipt = json.loads(RECEIPT.read_bytes())
    for item in receipt["copias_versionadas"]:
        stored = (root / item["caminho"]).read_bytes()
        assert sha256(stored).hexdigest() == item["sha256"], item["caminho"]
        if item["compactacao_adicional"]:
            stored = gzip.decompress(stored)
        assert sha256(stored).hexdigest() == item["sha256_origem"], item["caminho"]
    return receipt


def verify():
    receipt = verify_receipt()
    services = data("servicos.json")
    summary = data("estatisticas.json")
    projects = {identifier: item["project"] for identifier, item in services.items()}
    conditions = defaultdict(dict)
    for row in load_rows(ARCHIVE / "avaliacoes.jsonl.gz"):
        key = f'{row["model"]}/{row["k"]}/{row["arm"]}'
        identifier = row["id"]
        assert identifier not in conditions[key], (key, identifier)
        acceptable = set(services[identifier]["codes"])
        rank = next((i for i, code in enumerate(row["candidates"], 1) if code in acceptable), None)
        assert rank == row["first_acceptable_rank"], (key, identifier)
        assert (row["outcome"] == "correct") == bool(acceptable.intersection(row["selected"])), (key, identifier)
        conditions[key][identifier] = row
    assert len(conditions) == receipt["condicoes"]
    assert sum(map(len, conditions.values())) == receipt["avaliacoes"]
    assert conditions.keys() == summary["conditions"].keys()
    for key, rows in conditions.items():
        assert rows.keys() == services.keys()
        reference = summary["conditions"][key]
        assert summarize(rows.values()) == reference["total"], key
        for origin in reference["origin"]:
            actual = summarize([r for identifier, r in rows.items() if services[identifier]["origin"] == origin])
            assert actual == reference["origin"][origin], (key, origin)
        if key in summary["contrasts"]:
            prefix = key.rsplit("/", 1)[0]
            reused = pair(conditions[f"{prefix}/chain-kg"], rows, list(services), projects)
            assert reused == summary["contrasts"][key], key
    print(f"{len(conditions)} condições, {receipt['avaliacoes']} avaliações e {len(summary['contrasts'])} contrastes conferidos.")


if __name__ == "__main__":
    verify()
