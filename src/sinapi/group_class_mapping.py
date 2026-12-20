"""Optional mapping from taxonomy groups to SINAPI metadata classes.

The mapping is used only when an experiment explicitly enables class filtering.
Class labels must match the ``metadata.classe`` values indexed from the SINAPI
workbook exactly.
"""

from __future__ import annotations


GROUP_TO_SINAPI_CLASSES: dict[str, list[str]] = {
    "hidrossanitario": [
        "ASTU - ASSENTAMENTO DE TUBOS E PECAS",
        "DROP - DRENAGEM/OBRAS DE CONTENCAO/POCOS DE VISITA E CAIX",
        "INHI - INSTALACOES HIDRO SANITARIAS",
        "LIPR - LIGACOES PREDIAIS AGUA/ESGOTO/ENERGIA/TELEFONE",
    ],
    "eletrica": [
        "INEL - INSTALACAO ELETRICA/ELETRIFICACAO E ILUMINACAO EXT",
        "INES - INSTALACOES ESPECIAIS",
        "LIPR - LIGACOES PREDIAIS AGUA/ESGOTO/ENERGIA/TELEFONE",
    ],
    "cobertura": [
        "COBE - COBERTURA",
    ],
    "pinturas": [
        "PINT - PINTURAS",
    ],
    "revestimento": [
        "REVE - REVESTIMENTO E TRATAMENTO DE SUPERFICIES",
    ],
    "pisos": [
        "PAVI - PAVIMENTACAO",
        "PISO - PISOS",
    ],
    "esquadrias": [
        "ESQV - ESQUADRIAS/FERRAGENS/VIDROS",
    ],
    "impermeabilizacoes": [
        "IMPE - IMPERMEABILIZACOES E PROTECOES DIVERSAS",
    ],
    "parede_paineis": [
        "PARE - PAREDES/PAINEIS",
    ],
    "fundacoes_estrutura": [
        "ESCO - ESCORAMENTO",
        "FUES - FUNDACOES E ESTRUTURAS",
        "MOVT - MOVIMENTO DE TERRA",
    ],
}


def get_sinapi_classes_for_group(group: str) -> list[str]:
    """Return the SINAPI classes mapped to a taxonomy group."""
    return list(GROUP_TO_SINAPI_CLASSES.get(group, []))


def build_group_class_metadata_filters(group: str) -> list[tuple[str, str]]:
    """Build OR filters for ``metadata.classe`` from a taxonomy group."""
    return [("classe", value) for value in get_sinapi_classes_for_group(group)]
