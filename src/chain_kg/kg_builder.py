"""Compatibilidade temporária para o builder canônico do GraphDB.

O fluxo atual não lê mais os JSONs antigos da taxonomia. Novas integrações
devem importar ``src.sinapi_graphdb.scripts.kg_builder`` diretamente.
"""

from src.sinapi_graphdb.scripts.kg_builder import (
    DEFAULT_INPUT,
    DEFAULT_OUTPUT,
    KG,
    RES,
    build_graph,
    build_ttl,
    main,
)

DEFAULT_KG_PATH = DEFAULT_OUTPUT

__all__ = [
    "DEFAULT_INPUT",
    "DEFAULT_KG_PATH",
    "DEFAULT_OUTPUT",
    "KG",
    "RES",
    "build_graph",
    "build_ttl",
    "main",
]


if __name__ == "__main__":
    main()
