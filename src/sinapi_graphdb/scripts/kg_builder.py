"""Gera o Turtle do SINAPI exclusivamente a partir do JSON-LD canônico."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

from rdflib import Graph, Namespace
from rdflib.namespace import OWL, RDF, RDFS, XSD

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from src.sinapi_graphdb.scripts.rdf_canonical import (  # noqa: E402
    CanonicalRDFError,
    load_jsonld_graph,
)


BASE_IRI = "https://example.org/sinapi-kg/"
KG = Namespace(f"{BASE_IRI}ontology/")
RES = Namespace(f"{BASE_IRI}resource/")

DEFAULT_INPUT = REPOSITORY_ROOT / "src/sinapi_graphdb/data/sinapi_kg.jsonld"
DEFAULT_OUTPUT = REPOSITORY_ROOT / "src/sinapi_graphdb/kg/sinapi_kg.ttl"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _bind_namespaces(graph: Graph) -> None:
    graph.bind("kg", KG, replace=True)
    graph.bind("res", RES, replace=True)
    graph.bind("rdf", RDF, replace=True)
    graph.bind("rdfs", RDFS, replace=True)
    graph.bind("owl", OWL, replace=True)
    graph.bind("xsd", XSD, replace=True)


def build_graph(input_path: Path = DEFAULT_INPUT) -> Graph:
    """Carrega o JSON-LD canônico sem inferir ou reescrever seus dados."""
    graph = load_jsonld_graph(input_path)
    _bind_namespaces(graph)
    return graph


def build_ttl(
    input_path: Path = DEFAULT_INPUT,
    output_path: Path = DEFAULT_OUTPUT,
) -> dict[str, object]:
    """Gera Turtle determinístico e publica somente após verificar equivalência."""
    source = build_graph(input_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=f".{output_path.name}.",
            suffix=".tmp",
            dir=output_path.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
        source.serialize(destination=temporary_path, format="longturtle")

        rebuilt = Graph()
        rebuilt.parse(temporary_path, format="turtle")
        if set(source) != set(rebuilt):
            missing = len(set(source) - set(rebuilt))
            added = len(set(rebuilt) - set(source))
            raise CanonicalRDFError(
                f"TTL divergente: {missing} triplas ausentes e {added} adicionadas."
            )
        os.chmod(temporary_path, 0o644)
        os.replace(temporary_path, output_path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    return {
        "input": str(input_path),
        "output": str(output_path),
        "triples": len(source),
        "output_sha256": _sha256(output_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Gera o TTL do SINAPI a partir do JSON-LD canônico."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    print(
        json.dumps(
            build_ttl(args.input, args.output),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
