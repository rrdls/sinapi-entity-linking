"""Build Qdrant documents from the Chain KG RDF graph."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from langchain_core.documents import Document
from rdflib import Graph, RDF, RDFS, URIRef

from .kg_builder import KG
from .kg_store import DEFAULT_KG_PATH, rdf_attribute_evidence


STRUCTURAL_PREDICATES = {
    "codigoSinapi",
    "descricao",
    "paginaPdf",
    "imagem",
    "classeSinapiCodigo",
    "classeSinapiDescricao",
    "escopoClasseSinapi",
    "classeSinapiFonte",
    "fonteSinapi",
    "macroclasseSinapi",
    "macroclasseSinapiDescricao",
    "grupoSinapi",
    "grupoFuncionalId",
    "grupoFuncionalLabel",
    "agrupaGrupoSinapi",
    "introducaoCaderno",
    "escopoCaderno",
    "numeroRevisaoSinapi",
    "itemComposicaoDescricao",
    "COMPONENTE",
    "pertenceAoCaderno",
    "pertenceAClasseSinapi",
    "pertenceAGrupoFuncional",
}


def build_chain_kg_service_documents(
    kg_path: str | Path = DEFAULT_KG_PATH,
    *,
    limit: int | None = None,
    include_attribute_evidence: bool = False,
) -> list[Document]:
    """Converte ``kg:ServicoSinapi`` em documentos Qdrant.

    O texto vetorizado é somente ``kg:descricao``. O restante do KG entra como
    metadata para filtro, auditoria e re-ranking posterior.
    O formato padrão reproduz os metadados esperados pelos preflights históricos.
    """
    path = Path(kg_path)
    graph = Graph()
    graph.parse(path, format="json-ld" if path.suffix.lower() == ".jsonld" else "turtle")

    documents: list[Document] = []
    services = sorted(graph.subjects(RDF.type, KG.ServicoSinapi), key=str)
    for service_uri in services:
        code = _literal(graph, service_uri, KG.codigoSinapi)
        description = _literal(graph, service_uri, KG.descricao)
        if not code or not description:
            continue

        caderno_uri = graph.value(service_uri, KG.pertenceAoCaderno)
        component_uri = graph.value(service_uri, KG.COMPONENTE)
        caderno = _caderno_id(graph, caderno_uri)
        component = _label(graph, component_uri)
        normalized_component = _normalized_component_label(graph, component_uri)
        class_codes = _class_codes(graph, service_uri)
        attributes = _service_attributes(graph, service_uri)
        functional_group = _functional_group(graph, service_uri)
        composition_items = sorted(
            {
                str(item).strip()
                for item in graph.objects(service_uri, KG.itemComposicaoDescricao)
                if str(item).strip()
            }
        )

        attribute_names = sorted(attributes)
        attribute_values = sorted({value for value in attributes.values() if value})
        metadata: dict[str, Any] = {
            "point_id": _point_id(service_uri),
            "kg_uri": str(service_uri),
            "document_type": "chain_kg_service",
            "codigo": code,
            "codigo_sinapi": code,
            "descricao": description,
            "classe": class_codes[0] if class_codes else None,
            "classe_sinapi": class_codes,
            "classe_sinapi_primary": class_codes[0] if class_codes else None,
            "caderno": caderno,
            "componente": component,
            "normalized_component": normalized_component,
            "attributes": attributes,
            "attribute_names": attribute_names,
            "attribute_values": attribute_values,
            "attribute_pairs": [
                f"{name}={attributes[name]}"
                for name in attribute_names
                if attributes.get(name)
            ],
            "attributes_count": len(attributes),
            "composition_items": composition_items,
            "composition_items_count": len(composition_items),
            "pagina_pdf": _int_or_none(_literal(graph, service_uri, KG.paginaPdf)),
            "imagem": _literal(graph, service_uri, KG.imagem) or None,
            "fonte_sinapi": _literal(graph, service_uri, KG.fonteSinapi) or None,
            "macroclasse_sinapi": _literal(graph, service_uri, KG.macroclasseSinapi) or None,
            "macroclasse_sinapi_descricao": (
                _literal(graph, service_uri, KG.macroclasseSinapiDescricao) or None
            ),
            "grupo_sinapi": _literal(graph, service_uri, KG.grupoSinapi) or None,
            "grupo_funcional_id": functional_group["id"],
            "grupo_funcional_label": functional_group["label"],
            "grupo_funcional_uri": functional_group["uri"],
            "numero_revisao_sinapi": (
                _literal(graph, service_uri, KG.numeroRevisaoSinapi) or None
            ),
            "kg_source": str(kg_path),
        }
        if include_attribute_evidence:
            metadata["attribute_evidence"] = rdf_attribute_evidence(graph, service_uri)
        documents.append(Document(page_content=description, metadata=metadata))
        if limit is not None and len(documents) >= limit:
            break

    return documents


def chain_kg_qdrant_ids(documents: list[Document]) -> list[str]:
    """Retorna IDs determinísticos para upsert/reseed dos serviços do KG."""
    return [str(document.metadata["point_id"]) for document in documents]


def _point_id(service_uri: URIRef) -> str:
    return str(uuid5(NAMESPACE_URL, str(service_uri)))


def _label(graph: Graph, uri: Any) -> str | None:
    if uri is None:
        return None
    label = graph.value(uri, RDFS.label)
    return str(label) if label is not None else str(uri).rsplit("/", 1)[-1]


def _normalized_component_label(graph: Graph, component_uri: Any) -> str | None:
    if component_uri is None:
        return None
    normalized_uri = graph.value(component_uri, KG.normalizadoComo)
    if normalized_uri is None:
        return None
    return _label(graph, normalized_uri)


def _literal(graph: Graph, uri: Any, predicate: URIRef) -> str:
    if uri is None:
        return ""
    value = graph.value(uri, predicate)
    return str(value).strip() if value is not None else ""


def _caderno_id(graph: Graph, uri: Any) -> str | None:
    if uri is None:
        return None
    return _literal(graph, uri, KG.cadernoId) or _label(graph, uri)


def _class_codes(graph: Graph, service_uri: URIRef) -> list[str]:
    codes = {
        str(code).strip()
        for code in graph.objects(service_uri, KG.classeSinapiCodigo)
        if str(code).strip()
    }
    for class_uri in graph.objects(service_uri, KG.pertenceAClasseSinapi):
        code = _literal(graph, class_uri, KG.classeSinapiCodigo)
        if code:
            codes.add(code)
    return sorted(codes)


def _functional_group(graph: Graph, service_uri: URIRef) -> dict[str, str | None]:
    group_uri = graph.value(service_uri, KG.pertenceAGrupoFuncional)
    if group_uri is None:
        return {
            "id": None,
            "label": None,
            "uri": None,
        }
    return {
        "id": _literal(graph, group_uri, KG.grupoFuncionalId) or None,
        "label": _literal(graph, group_uri, KG.grupoFuncionalLabel) or None,
        "uri": str(group_uri),
    }


def _service_attributes(graph: Graph, service_uri: URIRef) -> dict[str, str]:
    attributes: dict[str, str] = {}
    for predicate, value in graph.predicate_objects(service_uri):
        if not str(predicate).startswith(str(KG)):
            continue
        attr_name = str(predicate).replace(str(KG), "")
        if attr_name in STRUCTURAL_PREDICATES:
            continue
        value_label = _label(graph, value)
        if value_label:
            attributes[attr_name] = value_label
    return dict(sorted(attributes.items()))


def _int_or_none(value: str) -> int | None:
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None
