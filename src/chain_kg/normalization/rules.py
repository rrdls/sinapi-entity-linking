"""Deterministic normalization rules for ``src/taxonomy_deprecated/composicao_v2``."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class NestedComponentRule:
    """Replace a nested COMPONENTE class by a contextual semantic class."""

    caderno: str
    path: tuple[str, ...]
    replacement: str


NESTED_COMPONENT_RULES: tuple[NestedComponentRule, ...] = (
    NestedComponentRule(
        "SINAPI-CT-ARGAMASSAS",
        ("Argamassas auxiliares para Chapisco", "Chapisco rolado", "Argamassa industrializada"),
        "COMPOSICAO_DA_ARGAMASSA",
    ),
    NestedComponentRule(
        "SINAPI-CT-DUTOS-PARA-AR-CONDICIONADO",
        (
            "INSTALAÇÃO DE PEÇA RETANGULAR EM CHAPA DE AÇO GALVANIZADO PARA SISTEMA DE DUTO DE AR CONDICIONADO (INCLUSO FABRICAÇÃO)",
            "DUTO",
        ),
        "ELEMENTO",
    ),
    NestedComponentRule(
        "SINAPI-CT-FORROS",
        ("ACABAMENTOS PARA FORROS", "RODA-FORRO"),
        "ACABAMENTO",
    ),
    NestedComponentRule(
        "SINAPI-CT-INSTALACOES-DE-AR-CONDICIONADO-EM-COBRE",
        ("INSTALAÇÃO DE AR CONDICIONADO EM COBRE", "REFNETE"),
        "TIPO_DE_PECA",
    ),
    NestedComponentRule(
        "SINAPI-CT-INSTALACOES-DE-DIVISORIAS-DIVERSAS",
        ("DIVISÓRIA SANITÁRIA", "VIDRO", "PORTA"),
        "CONFIGURACAO",
    ),
    NestedComponentRule(
        "SINAPI-CT-INSTALACOES-ELETRICAS-REDE-DE-DISTRIBUICAO",
        ("ESTRUTURA REDE AÉREA", "COMPACTA", "CABO MENSAGEIRO"),
        "TIPO_DE_CONDUTOR",
    ),
    NestedComponentRule(
        "SINAPI-CT-LIGACOES-PREDIAIS-DE-AGUA-E-ESGOTO",
        ("LIGAÇÃO PREDIAL DE ÁGUA", "COTOVELO COMPRESSÃO"),
        "TIPO_DE_CONEXAO",
    ),
    NestedComponentRule(
        "SINAPI-CT-LOCACAO-DE-OBRAS",
        ("LOCAÇÃO", "LOCAÇÃO DE OBRA", "PRAÇAS"),
        "TIPO_DE_OBRA",
    ),
    NestedComponentRule(
        "SINAPI-CT-PINTURA-EXTERNA",
        ("SERVIÇOS DE PINTURA EXTERNA", "TINTA TEXTURIZADA ACRÍLICA", "MOLDURAS"),
        "SUPERFICIE_DE_APLICACAO",
    ),
    NestedComponentRule(
        "SINAPI-CT-TRANSPORTE-FLUVIAL-CARGA-E-DESCARGA",
        ("CARGA E DESCARGA", "MANUAL", "JANELA OU PORTA"),
        "TIPO_DE_CARGA",
    ),
)


LOUCAS_E_METAIS_ITEM_INCLUSO_PATHS: tuple[tuple[str, ...], ...] = (
    ("KIT", "LAVATÓRIO", "TANQUE", "MÁRMORE SINTÉTICO", "COM COLUNA", "SIFÃO FLEXÍVEL EM PVC", "VÁLVULA PLÁSTICA", "TORNEIRA METÁLICA"),
    ("KIT", "LAVATÓRIO", "TANQUE", "MÁRMORE SINTÉTICO", "COM COLUNA", "SIFÃO FLEXÍVEL EM PVC", "VÁLVULA PLÁSTICA", "TORNEIRA PLÁSTICA"),
    ("KIT", "LAVATORIO", "TANQUE", "LOUCA", "VALVULA METALICA"),
    ("KIT", "LAVATORIO", "LOUCA", "SIFAO FLEXIVEL PVC"),
    ("KIT", "BANCADA LAVATORIO", "MARMORE BRANCO", "CUBA LOUCA"),
    ("KIT", "BANCADA COZINHA", "GRANITO CINZA", "CUBA AÇO"),
)


def nested_component_replacements() -> dict[tuple[str, tuple[str, ...]], str]:
    """Return path-specific replacements keyed by ``(caderno, path)``."""
    replacements = {
        (rule.caderno, rule.path): rule.replacement for rule in NESTED_COMPONENT_RULES
    }
    for path in LOUCAS_E_METAIS_ITEM_INCLUSO_PATHS:
        replacements[("SINAPI-CT-LOUCAS-E-METAIS", path)] = "ITEM_INCLUSO"
    return replacements

