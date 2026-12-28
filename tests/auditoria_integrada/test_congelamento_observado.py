"""Show what is accepted before first freeze, using copies of the public fixture."""

from copy import deepcopy
import json
import os
from pathlib import Path
from shutil import copyfile

import pytest

from evaluation_kg.benchmark_artifacts import digest_file
from evaluation_kg.campaign_freeze import read_fixture


@pytest.fixture
def fixture(tmp_path):
    default = Path(__file__).resolve().parents[2]
    parent = Path(os.environ.get("COSTLINK_DEFINITIVE_FIXTURE", str(default)))
    if not (parent / "avaliacao/gold.json").is_file():
        pytest.skip("Aponte COSTLINK_DEFINITIVE_FIXTURE para o checkout da tag avaliacao-definitiva-2026-12-25")
    names = (
        "REGISTRO-AVALIACAO-INDEPENDENTE.json", "configuracao.json", "entradas.jsonl", "gold.json",
        "servicos.json", "proveniencia.json", "atributos-a02/referencias-a02.json",
    )
    for name in names:
        destination = tmp_path / "avaliacao" / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        copyfile(parent / "avaliacao" / name, destination)
    return tmp_path


def test_fixture_permite_texto_trocado_sem_alterar_registro_definitivo(fixture):
    register, config, rows = read_fixture(fixture)
    entries = fixture / "avaliacao/entradas.jsonl"
    previous_digest = digest_file(entries)
    items = [json.loads(line) for line in entries.read_text().splitlines()]
    changed_id = items[0]["chunk_id"]
    items[0]["text"] = "Serviço-alvo: entrada trocada apenas na cópia de auditoria."
    entries.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8")
    copied_register, copied_config, copied = read_fixture(fixture)
    assert register == copied_register and config == copied_config
    assert len(copied) == len(rows) == 862
    assert digest_file(entries) != previous_digest
    assert next(x["chunk"]["text"] for x in copied if x["chunk"]["chunk_id"] == changed_id) == items[0]["text"]


def test_fixture_permite_trocar_atributos_a02_conservando_codigos(fixture):
    original_register, config, rows = read_fixture(fixture)
    path = fixture / "avaliacao/atributos-a02/referencias-a02.json"
    original_digest = digest_file(path)
    items = json.loads(path.read_bytes())
    a02 = deepcopy(items)
    a02[0]["gold_items"][0]["gold_extraction"] = {"ATRIBUTO_SINTETICO": "VALOR TROCADO"}
    path.write_text(json.dumps(a02), encoding="utf-8")
    assert digest_file(path) != original_digest
    copied_register, copied_config, copied = read_fixture(fixture)
    assert copied == rows
    assert copied_register == original_register and copied_config == config
