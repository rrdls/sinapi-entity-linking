"""Representação determinística e sem perdas de grafos RDF em JSON-LD."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from rdflib import BNode, Graph, Literal, URIRef


class CanonicalRDFError(ValueError):
    """Erro de validação do formato RDF canônico."""


def _assert_supported_graph(graph: Graph, *, allow_empty: bool = False) -> None:
    if not graph and not allow_empty:
        raise CanonicalRDFError("O grafo RDF está vazio.")
    if any(isinstance(term, BNode) for triple in graph for term in triple):
        raise CanonicalRDFError(
            "O formato canônico não aceita nós em branco; use URIs explícitas."
        )


def _jsonld_object(term: URIRef | Literal) -> dict[str, str]:
    if isinstance(term, URIRef):
        return {"@id": str(term)}
    if not isinstance(term, Literal):
        raise CanonicalRDFError(f"Objeto RDF não suportado: {type(term).__name__}")

    value = {"@value": str(term)}
    if term.language:
        value["@language"] = term.language
    elif term.datatype:
        value["@type"] = str(term.datatype)
    return value


def _object_sort_key(value: dict[str, str]) -> tuple[str, str, str, str]:
    return (
        value.get("@id", ""),
        value.get("@value", ""),
        value.get("@type", ""),
        value.get("@language", ""),
    )


def graph_to_jsonld_data(graph: Graph) -> list[dict[str, object]]:
    """Converte o grafo em JSON-LD expandido com ordenação estável."""
    _assert_supported_graph(graph)
    grouped: dict[str, dict[str, list[dict[str, str]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for subject, predicate, obj in graph:
        if not isinstance(subject, URIRef) or not isinstance(predicate, URIRef):
            raise CanonicalRDFError("Sujeitos e predicados devem possuir URIs explícitas.")
        grouped[str(subject)][str(predicate)].append(_jsonld_object(obj))

    documents: list[dict[str, object]] = []
    for subject in sorted(grouped):
        document: dict[str, object] = {"@id": subject}
        for predicate in sorted(grouped[subject]):
            document[predicate] = sorted(
                grouped[subject][predicate],
                key=_object_sort_key,
            )
        documents.append(document)
    return documents


def graph_to_canonical_jsonld(graph: Graph) -> str:
    """Serializa o grafo em JSON-LD determinístico."""
    return (
        json.dumps(
            graph_to_jsonld_data(graph),
            ensure_ascii=False,
            indent=2,
            sort_keys=False,
        )
        + "\n"
    )


def write_canonical_jsonld(graph: Graph, output_path: Path) -> Path:
    """Grava JSON-LD canônico no caminho informado."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(graph_to_canonical_jsonld(graph), encoding="utf-8")
    return output_path


def load_jsonld_graph(path: Path) -> Graph:
    """Carrega e valida um arquivo JSON-LD canônico."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CanonicalRDFError(f"JSON-LD inválido em {path}: {exc}") from exc
    if not isinstance(data, list):
        raise CanonicalRDFError("O JSON-LD canônico deve conter uma lista expandida.")

    graph = Graph()
    try:
        graph.parse(data=json.dumps(data, ensure_ascii=False), format="json-ld")
    except Exception as exc:
        raise CanonicalRDFError(f"Não foi possível interpretar o JSON-LD: {exc}") from exc
    _assert_supported_graph(graph)
    return graph

