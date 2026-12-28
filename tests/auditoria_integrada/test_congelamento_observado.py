"""Show what is accepted before first freeze, using copies of the public fixture."""

from copy import deepcopy
import json
import os
from pathlib import Path
from shutil import copyfile

import pytest

from evaluation_kg.benchmark_artifacts import digest_file
from evaluation_kg.campaign_freeze import INPUTS, frozen_manifest, read_fixture


@pytest.fixture
def fixture(tmp_path):
    default = Path(__file__).resolve().parents[2]
    parent = Path(os.environ.get("COSTLINK_DEFINITIVE_FIXTURE", str(default)))
    if not (parent / "avaliacao/gold.json").is_file():
        pytest.skip("Aponte COSTLINK_DEFINITIVE_FIXTURE para o checkout da tag avaliacao-definitiva-2026-12-25")
    for name in INPUTS:
        destination = tmp_path / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        copyfile(parent / name, destination)
    return tmp_path


def test_fixture_rejeita_texto_trocado_sem_alterar_registro_definitivo(fixture):
    register, config, rows = read_fixture(fixture)
    entries = fixture / "avaliacao/entradas.jsonl"
    previous_digest = digest_file(entries)
    items = [json.loads(line) for line in entries.read_text().splitlines()]
    items[0]["text"] = "Serviço-alvo: entrada trocada apenas na cópia de auditoria."
    entries.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8")
    assert len(rows) == 862 and register["configuracao"]["condicoes"] == 80
    assert config["current_input_register"] == digest_file(fixture / "avaliacao/REGISTRO-AVALIACAO-INDEPENDENTE.json")
    assert digest_file(entries) != previous_digest
    with pytest.raises(ValueError, match="entradas.jsonl"):
        read_fixture(fixture)


def test_fixture_rejeita_atributos_a02_trocados_com_codigos_preservados(fixture):
    read_fixture(fixture)
    path = fixture / "avaliacao/atributos-a02/referencias-a02.json"
    original_digest = digest_file(path)
    items = json.loads(path.read_bytes())
    a02 = deepcopy(items)
    a02[0]["gold_items"][0]["gold_extraction"] = {"ATRIBUTO_SINTETICO": "VALOR TROCADO"}
    path.write_text(json.dumps(a02), encoding="utf-8")
    assert digest_file(path) != original_digest
    with pytest.raises(ValueError, match="referencias-a02.json"):
        read_fixture(fixture)


def test_manifesto_definitivo_cobre_862_servicos_por_condicao(fixture):
    manifest = frozen_manifest(Path(__file__).resolve().parents[2], fixture)
    assert len(manifest["conditions"]) == 80
    assert len(manifest["corpus"]["service_ids"]) == 862
    assert manifest["corpus"]["records"] == 68960
