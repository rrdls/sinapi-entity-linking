"""Local RDF store and deterministic retrieval for ``chain_kg``."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rdflib import Graph, RDF, RDFS, URIRef

from .iri import BASE_IRI, slugify
from .kg_builder import KG


DEFAULT_KG_PATH = Path("src/sinapi_graphdb/kg/sinapi_kg.ttl")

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
    "normalizedComponentId",
    "COMPONENTE",
    "normalizadoComo",
    "pertenceAoCaderno",
    "pertenceAClasseSinapi",
    "pertenceAGrupoFuncional",
}


@dataclass(frozen=True)
class ServiceCandidate:
    codigo_sinapi: str
    descricao: str
    caderno: str
    componente: str
    grupo_sinapi: str | None = None
    grupo_funcional_id: str | None = None
    grupo_funcional_label: str | None = None
    attributes: dict[str, str] = field(default_factory=dict)
    matched_attributes: dict[str, str] = field(default_factory=dict)
    composition_items: list[str] = field(default_factory=list)
    score: int = 0
    kg_uri: str | None = None
    attribute_evidence: dict[str, list[str]] = field(default_factory=dict)

    def model_dump(self) -> dict[str, Any]:
        return {
            "codigo_sinapi": self.codigo_sinapi,
            "descricao": self.descricao,
            "caderno": self.caderno,
            "componente": self.componente,
            "grupo_sinapi": self.grupo_sinapi,
            "grupo_funcional_id": self.grupo_funcional_id,
            "grupo_funcional_label": self.grupo_funcional_label,
            "attributes": self.attributes,
            "matched_attributes": self.matched_attributes,
            "composition_items": self.composition_items,
            "score": self.score,
            "kg_uri": self.kg_uri,
            "attribute_evidence": self.attribute_evidence,
        }


def rdf_attribute_evidence(graph: Graph, service_uri: URIRef) -> dict[str, list[str]]:
    """Collect RDF attribute labels for one service, with a fallback for unlabeled terms."""
    evidence: dict[str, set[str]] = {}
    for predicate, value in graph.predicate_objects(service_uri):
        predicate_iri = str(predicate)
        if not predicate_iri.startswith(str(KG)):
            continue
        name = predicate_iri.removeprefix(str(KG))
        if name in STRUCTURAL_PREDICATES:
            continue
        labels = [str(label) for label in graph.objects(value, RDFS.label)]
        evidence.setdefault(name, set()).update(labels or [str(value)])
    return {name: sorted(values) for name, values in sorted(evidence.items())}


class KGStore:
    """Small rdflib-backed store. The interface can later point to GraphDB."""

    def __init__(self, kg_path: str | Path = DEFAULT_KG_PATH):
        self.kg_path = Path(kg_path)
        self.graph = Graph()
        self.graph.parse(self.kg_path, format="turtle")

    @staticmethod
    def _label(graph: Graph, uri: URIRef) -> str:
        label = graph.value(uri, RDFS.label)
        return str(label) if label is not None else str(uri).rsplit("/", 1)[-1]

    @staticmethod
    def _literal(graph: Graph, uri: URIRef, predicate: URIRef) -> str:
        value = graph.value(uri, predicate)
        return str(value) if value is not None else ""

    def classification_context(self) -> str:
        lines = []
        for caderno_id, componentes in self.classification_entries().items():
            if componentes:
                lines.append(f"{caderno_id}: {', '.join(componentes)}")
        return "\n".join(lines)

    def classification_entries(self) -> dict[str, list[str]]:
        entries: dict[str, list[str]] = {}
        for caderno in sorted(self.graph.subjects(RDF.type, KG.CadernoTecnico), key=str):
            caderno_id = self._literal(self.graph, caderno, KG.cadernoId) or self._label(
                self.graph, caderno
            )
            componentes = [
                self._label(self.graph, comp)
                for comp in self.graph.objects(caderno, KG.possuiComponente)
            ]
            entries[caderno_id] = sorted(set(componentes))
        return dict(sorted(entries.items()))

    def list_cadernos(self) -> list[str]:
        return list(self.classification_entries().keys())

    def get_caderno_scope(self, caderno: str) -> str:
        caderno_slug = slugify(caderno)
        for caderno_uri in self.graph.subjects(RDF.type, KG.CadernoTecnico):
            caderno_id = self._literal(self.graph, caderno_uri, KG.cadernoId) or self._label(
                self.graph,
                caderno_uri,
            )
            if slugify(caderno_id) != caderno_slug:
                continue
            return self._literal(self.graph, caderno_uri, KG.escopoCaderno)
        return ""

    def list_sinapi_classes(self) -> dict[str, str]:
        classes: dict[str, str] = {}
        for classe in self.graph.subjects(RDF.type, KG.ClasseSinapi):
            code = self._literal(self.graph, classe, KG.classeSinapiCodigo)
            if not code:
                continue
            description = self._literal(self.graph, classe, KG.classeSinapiDescricao)
            scope = self._literal(self.graph, classe, KG.escopoClasseSinapi)
            classes.setdefault(code, self._format_class_description(description, scope))
        for caderno in self.graph.subjects(RDF.type, KG.CadernoTecnico):
            code = self._literal(self.graph, caderno, KG.classeSinapiCodigo)
            if not code:
                continue
            description = self._literal(self.graph, caderno, KG.classeSinapiDescricao)
            classes.setdefault(code, description)
        return dict(sorted(classes.items()))

    @staticmethod
    def _format_class_description(description: str, scope: str) -> str:
        description = description.strip()
        scope = scope.strip()
        if description and scope:
            return f"{description}\n  Escopo: {scope}"
        return description or scope

    def list_cadernos_by_sinapi_class(self, classe_codigo: str) -> list[str]:
        wanted = slugify(classe_codigo)
        cadernos = []
        for caderno in self.graph.subjects(RDF.type, KG.CadernoTecnico):
            codes = self._sinapi_class_codes(caderno)
            if wanted not in {slugify(code) for code in codes}:
                continue
            caderno_id = self._literal(self.graph, caderno, KG.cadernoId) or self._label(
                self.graph, caderno
            )
            cadernos.append(caderno_id)
        return sorted(set(cadernos))

    def list_functional_groups(self, classe_codigo: str | None = None) -> list[dict[str, Any]]:
        wanted = slugify(classe_codigo) if classe_codigo else None
        groups: list[dict[str, Any]] = []
        for group_uri in self.graph.subjects(RDF.type, KG.GrupoFuncional):
            code = self._literal(self.graph, group_uri, KG.classeSinapiCodigo)
            if wanted and slugify(code) != wanted:
                continue
            group_id = self._literal(self.graph, group_uri, KG.grupoFuncionalId)
            label = self._literal(self.graph, group_uri, KG.grupoFuncionalLabel)
            grupos_sinapi = sorted(
                {
                    str(grupo).strip()
                    for grupo in self.graph.objects(group_uri, KG.agrupaGrupoSinapi)
                    if str(grupo).strip()
                }
            )
            groups.append(
                {
                    "classe": code,
                    "grupo_funcional_id": group_id,
                    "grupo_funcional_label": label,
                    "grupos_sinapi": grupos_sinapi,
                    "uri": str(group_uri),
                }
            )
        return sorted(groups, key=lambda item: (item["classe"], item["grupo_funcional_id"]))

    def classification_context_by_sinapi_class(self, classe_codigo: str) -> str:
        grouped: dict[str, set[str]] = {}
        for entry in self.component_entries_by_sinapi_class(classe_codigo):
            grouped.setdefault(entry["caderno"], set()).add(entry["componente"])
        lines = []
        for caderno_id, componentes in sorted(grouped.items()):
            if componentes:
                lines.append(f"{caderno_id}: {', '.join(sorted(componentes))}")
        return "\n".join(lines)

    def component_entries_by_sinapi_class(self, classe_codigo: str) -> list[dict[str, str]]:
        wanted = slugify(classe_codigo)
        entries: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for comp_uri in self.graph.subjects(RDF.type, KG.Componente):
            normalized_uri = self.graph.value(comp_uri, KG.normalizadoComo)
            subject_uri = normalized_uri if normalized_uri is not None else comp_uri
            codes = self._sinapi_class_codes(subject_uri)
            if wanted not in {slugify(code) for code in codes}:
                continue
            cad_uri = self.graph.value(subject_uri, KG.pertenceAoCaderno)
            if cad_uri is None:
                continue
            caderno_id = self._literal(self.graph, cad_uri, KG.cadernoId) or self._label(
                self.graph,
                cad_uri,
            )
            component = self._label(self.graph, subject_uri)
            signature = (caderno_id, component)
            if signature in seen:
                continue
            seen.add(signature)
            entries.append(
                {
                    "classe": classe_codigo,
                    "caderno": caderno_id,
                    "componente": component,
                }
            )
        return sorted(entries, key=lambda item: (item["caderno"], item["componente"]))

    def component_entries_by_functional_group(self, grupo_funcional_id: str | None) -> list[dict[str, str]]:
        wanted = slugify(grupo_funcional_id) if grupo_funcional_id is not None else None
        entries: list[dict[str, str]] = []
        seen: set[tuple[str, str, str, str]] = set()
        for group_uri in self.graph.subjects(RDF.type, KG.GrupoFuncional):
            group_id = self._literal(self.graph, group_uri, KG.grupoFuncionalId)
            if wanted is not None and slugify(group_id) != wanted:
                continue
            group_label = self._literal(self.graph, group_uri, KG.grupoFuncionalLabel)
            classe = self._literal(self.graph, group_uri, KG.classeSinapiCodigo)
            for service_uri in self.graph.subjects(KG.pertenceAGrupoFuncional, group_uri):
                comp_uri = self.graph.value(service_uri, KG.COMPONENTE)
                cad_uri = self.graph.value(service_uri, KG.pertenceAoCaderno)
                if comp_uri is None or cad_uri is None:
                    continue
                normalized_uri = self.graph.value(comp_uri, KG.normalizadoComo)
                subject_uri = normalized_uri if normalized_uri is not None else comp_uri
                caderno_id = self._literal(self.graph, cad_uri, KG.cadernoId) or self._label(
                    self.graph,
                    cad_uri,
                )
                component = self._label(self.graph, subject_uri)
                signature = (classe, caderno_id, component, group_id)
                if signature in seen:
                    continue
                seen.add(signature)
                entries.append(
                    {
                        "classe": classe,
                        "grupo_funcional_id": group_id,
                        "grupo_funcional_label": group_label,
                        "caderno": caderno_id,
                        "componente": component,
                    }
                )
        return sorted(
            entries,
            key=lambda item: (item["classe"], item["caderno"], item["componente"]),
        )

    def _sinapi_class_codes(self, subject: URIRef) -> set[str]:
        codes = {
            self._literal(self.graph, classe_uri, KG.classeSinapiCodigo)
            for classe_uri in self.graph.objects(subject, KG.pertenceAClasseSinapi)
        }
        codes.update(str(code) for code in self.graph.objects(subject, KG.classeSinapiCodigo))
        return {code for code in codes if code}

    def list_components(self, caderno: str) -> list[str]:
        caderno_slug = slugify(caderno)
        components = []
        for normalized_uri in self.graph.subjects(RDF.type, KG.NormalizedComponent):
            cad_uri = self.graph.value(normalized_uri, KG.pertenceAoCaderno)
            cad_id = self._literal(self.graph, cad_uri, KG.cadernoId) if cad_uri else ""
            if slugify(cad_id) == caderno_slug:
                components.append(self._label(self.graph, normalized_uri))
        if components:
            return sorted(set(components))
        for caderno_id, components in self.classification_entries().items():
            if slugify(caderno_id) == caderno_slug:
                return components
        return []

    def original_components_for_normalized(self, caderno: str, componente: str) -> list[str]:
        caderno_slug = slugify(caderno)
        componente_slug = slugify(componente)
        originals: list[str] = []
        for normalized_uri in self.graph.subjects(RDF.type, KG.NormalizedComponent):
            normalized_label = self._label(self.graph, normalized_uri)
            cad_uri = self.graph.value(normalized_uri, KG.pertenceAoCaderno)
            cad_id = self._literal(self.graph, cad_uri, KG.cadernoId) if cad_uri else ""
            if slugify(cad_id) != caderno_slug or slugify(normalized_label) != componente_slug:
                continue
            for comp_uri in self.graph.subjects(KG.normalizadoComo, normalized_uri):
                originals.append(self._label(self.graph, comp_uri))
        return sorted(set(originals)) or [componente]

    def get_component_attributes(self, caderno: str, componente: str) -> dict[str, list[str]]:
        combinations = self.get_component_attribute_combinations(caderno, componente)
        result: dict[str, set[str]] = {}
        for attrs in combinations:
            for attr_name, value in attrs.items():
                result.setdefault(attr_name, set()).add(value)
        return {key: sorted(values) for key, values in sorted(result.items())}

    def get_component_attribute_combinations(
        self,
        caderno: str,
        componente: str,
        *,
        functional_group_id: str | None = None,
    ) -> list[dict[str, str]]:
        caderno_slug = slugify(caderno)
        group_slug = slugify(functional_group_id) if functional_group_id else None
        original_components = {
            slugify(item) for item in self.original_components_for_normalized(caderno, componente)
        }
        if not original_components:
            original_components = {slugify(componente)}
        combinations: list[dict[str, str]] = []

        for comp_uri in self.graph.subjects(RDF.type, KG.Componente):
            comp_label = self._label(self.graph, comp_uri)
            cad_uri = self.graph.value(comp_uri, KG.pertenceAoCaderno)
            cad_id = self._literal(self.graph, cad_uri, KG.cadernoId) if cad_uri else ""
            if slugify(cad_id) != caderno_slug or slugify(comp_label) not in original_components:
                continue

            for service_uri in self.graph.subjects(KG.COMPONENTE, comp_uri):
                if group_slug and slugify(self._functional_group_metadata(service_uri)["id"]) != group_slug:
                    continue
                service_cad_uri = self.graph.value(service_uri, KG.pertenceAoCaderno)
                service_cad_id = (
                    self._literal(self.graph, service_cad_uri, KG.cadernoId)
                    if service_cad_uri
                    else ""
                )
                if slugify(service_cad_id) != caderno_slug:
                    continue

                attrs: dict[str, str] = {}
                for pred, value_uri in self.graph.predicate_objects(service_uri):
                    if not str(pred).startswith(str(KG)):
                        continue
                    attr_name = str(pred).replace(str(KG), "")
                    if attr_name in STRUCTURAL_PREDICATES:
                        continue
                    attrs[attr_name] = self._label(self.graph, value_uri)
                if attrs:
                    combinations.append(attrs)

        seen: set[tuple[tuple[str, str], ...]] = set()
        unique: list[dict[str, str]] = []
        for attrs in combinations:
            signature = tuple(sorted(attrs.items()))
            if signature in seen:
                continue
            seen.add(signature)
            unique.append(dict(sorted(attrs.items())))
        unique.sort(key=lambda item: tuple(item.items()))
        return unique

    def search_services(
        self,
        *,
        caderno: str,
        componente: str,
        attributes: dict[str, Any],
        limit: int = 20,
        functional_group_id: str | None = None,
    ) -> list[ServiceCandidate]:
        caderno_slug = slugify(caderno)
        componente_slug = slugify(componente)
        requested = {
            key.upper(): slugify(str(value))
            for key, value in attributes.items()
            if value not in (None, "", "n/a")
        }
        candidates = []

        for service_uri in self.graph.subjects(RDF.type, KG.ServicoSinapi):
            comp_uri = self.graph.value(service_uri, KG.COMPONENTE)
            cad_uri = self.graph.value(service_uri, KG.pertenceAoCaderno)
            if comp_uri is None or cad_uri is None:
                continue
            comp_label = self._label(self.graph, comp_uri)
            cad_id = self._literal(self.graph, cad_uri, KG.cadernoId) or self._label(self.graph, cad_uri)
            if slugify(cad_id) != caderno_slug or slugify(comp_label) != componente_slug:
                continue

            group_meta = self._functional_group_metadata(service_uri)
            if functional_group_id and slugify(group_meta["id"]) != slugify(functional_group_id):
                continue

            service_attrs: dict[str, str] = {}
            matched: dict[str, str] = {}
            for pred, value_uri in self.graph.predicate_objects(service_uri):
                if not str(pred).startswith(str(KG)):
                    continue
                attr_name = str(pred).replace(str(KG), "")
                if attr_name in STRUCTURAL_PREDICATES:
                    continue
                value_label = self._label(self.graph, value_uri)
                service_attrs[attr_name] = value_label
                if requested.get(attr_name.upper()) == slugify(value_label):
                    matched[attr_name] = value_label

            score = len(matched)
            candidates.append(
                ServiceCandidate(
                    codigo_sinapi=self._literal(self.graph, service_uri, KG.codigoSinapi),
                    descricao=self._literal(self.graph, service_uri, KG.descricao),
                    caderno=cad_id,
                    componente=comp_label,
                    grupo_sinapi=self._literal(self.graph, service_uri, KG.grupoSinapi) or None,
                    grupo_funcional_id=group_meta["id"] or None,
                    grupo_funcional_label=group_meta["label"] or None,
                    attributes=service_attrs,
                    matched_attributes=matched,
                    composition_items=sorted(
                        {
                            str(item)
                            for item in self.graph.objects(
                                service_uri,
                                KG.itemComposicaoDescricao,
                            )
                            if str(item).strip()
                        }
                    ),
                    score=score,
                    kg_uri=str(service_uri),
                    attribute_evidence=rdf_attribute_evidence(self.graph, service_uri),
                )
            )

        candidates.sort(key=lambda item: (-item.score, item.codigo_sinapi, item.descricao))
        return candidates[:limit]

    def _functional_group_metadata(self, service_uri: URIRef) -> dict[str, str]:
        group_uri = self.graph.value(service_uri, KG.pertenceAGrupoFuncional)
        if group_uri is None:
            return {"id": "", "label": ""}
        return {
            "id": self._literal(self.graph, group_uri, KG.grupoFuncionalId),
            "label": self._literal(self.graph, group_uri, KG.grupoFuncionalLabel),
        }
