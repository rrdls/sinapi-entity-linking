"""Regenera as tabelas e os CSVs das figuras a partir dos resultados arquivados."""

import argparse
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "avaliacao/reproducao"
REFERENCE = ROOT / "avaliacao/apuracao"
sys.path[:0] = [str(ROOT), str(ROOT / "analises/apuracao-integrada-campanha-definitiva")]
import extrair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("saida", type=Path, help="Diretório novo para os arquivos recalculados")
    out = parser.parse_args().saida.resolve()
    if out.is_relative_to(ROOT):
        parser.error("Escolha um diretório de saída fora do repositório.")
    out.mkdir(parents=True)
    for f in SOURCE.iterdir():
        shutil.copyfile(f, out / f.name)
    extrair.WORK = out
    import agregar

    agregar.main()
    checked = 0
    for path in sorted((out / "entrega").glob("*.csv")):
        assert path.read_bytes() == (REFERENCE / path.name).read_bytes(), path.name
        checked += 1
    for table in (32, 63, 64):
        name = f"Tabela-{table}.csv"
        shutil.copyfile(ROOT / "avaliacao/atributos-a02" / name, out / f"{table}-A02.csv")
    print(f"{checked} CSVs reapurados e conferidos. Os três CSVs A02 foram copiados em separado.")


if __name__ == "__main__":
    main()
