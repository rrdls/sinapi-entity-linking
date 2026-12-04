"""Stable IRI helpers for the SINAPI knowledge graph."""

from __future__ import annotations

import re
import unicodedata


BASE_IRI = "https://example.org/sinapi-kg/"


def slugify(value: str | None) -> str:
    """Return an ASCII identifier stable enough for RDF local names/paths."""
    text = str(value or "").strip()
    nfkd = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in nfkd if not unicodedata.combining(c))
    text = text.upper()
    text = re.sub(r"[^A-Z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text or "NA"


def caderno_id(caderno: str) -> str:
    return slugify(caderno)


def classe_sinapi_id(codigo: str) -> str:
    return slugify(codigo)


def grupo_funcional_id(classe_codigo: str, grupo_id: str) -> str:
    return f"{classe_sinapi_id(classe_codigo)}/{slugify(grupo_id)}"


def componente_id(caderno: str, componente: str) -> str:
    return f"{caderno_id(caderno)}/{slugify(componente)}"


def atributo_id(classe_semantica: str) -> str:
    return slugify(classe_semantica)


def valor_id(classe_semantica: str, rotulo: str) -> str:
    return f"{atributo_id(classe_semantica)}/{slugify(rotulo)}"


def servico_id(codigo_sinapi: str) -> str:
    return slugify(codigo_sinapi)
