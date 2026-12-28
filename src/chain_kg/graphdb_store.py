"""GraphDB-backed SPARQL store for ``chain_kg``."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from threading import local
from time import perf_counter
from typing import Any
from urllib.parse import unquote, urlsplit, urlunsplit

import requests
from src.retrieval_audit import ACTIVE, audit_scope, json_bytes
from src.sinapi.catalog_revision import DEFAULT_CATALOG_REPOSITORY

from .iri import BASE_IRI, caderno_id, slugify
from .kg_store import ServiceCandidate


DEFAULT_GRAPHDB_QUERY_ENDPOINT = os.getenv(
    "GRAPHDB_QUERY_ENDPOINT",
    "http://localhost:7200/repositories/sinapi-kg",
)
DEFAULT_CHAIN_KG_QUERY_ENDPOINT = os.getenv(
    "GRAPHDB_QUERY_ENDPOINT",
    f"http://localhost:7200/repositories/{DEFAULT_CATALOG_REPOSITORY}",
)

KG_NS = f"{BASE_IRI}ontology/"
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
_http = local()


def _query_session() -> requests.Session:
    if not hasattr(_http, "session"):
        _http.session = requests.Session()
    return _http.session


@dataclass(frozen=True)
class GraphDBConfig:
    query_endpoint: str = DEFAULT_GRAPHDB_QUERY_ENDPOINT
    username: str | None = os.getenv("GRAPHDB_USERNAME")
    password: str | None = os.getenv("GRAPHDB_PASSWORD")
    timeout_seconds: int = int(os.getenv("GRAPHDB_TIMEOUT_SECONDS", "30"))


class GraphDBPreflightError(RuntimeError):
    """The repository could not be used to start an official Chain KG run."""


def graphdb_endpoint_provenance(query_endpoint: str) -> dict[str, Any]:
    endpoint = urlsplit(query_endpoint)
    authority = endpoint.netloc.rsplit("@", 1)[-1]
    path = endpoint.path.rstrip("/")
    public_endpoint = urlunsplit((endpoint.scheme, authority, path, "", ""))
    return {
        "kg_backend": "graphdb",
        "graphdb_endpoint": public_endpoint,
        "graphdb_repository": unquote(path.rsplit("/", 1)[-1]),
        "graphdb_endpoint_redacted": bool(endpoint.query or endpoint.netloc != authority),
    }


class GraphDBKGStore:
    """GraphDB/RDF4J SPARQL backend with the same interface as ``KGStore``."""

    def __init__(
        self,
        query_endpoint: str = DEFAULT_GRAPHDB_QUERY_ENDPOINT,
        *,
        username: str | None = None,
        password: str | None = None,
        timeout_seconds: int = GraphDBConfig.timeout_seconds,
    ):
        self.config = GraphDBConfig(
            query_endpoint=query_endpoint,
            username=username or os.getenv("GRAPHDB_USERNAME"),
            password=password or os.getenv("GRAPHDB_PASSWORD"),
            timeout_seconds=timeout_seconds,
        )
        self.last_sparql_query: str | None = None
        self._captured_queries: ContextVar[list[str] | None] = ContextVar(
            "captured_sparql_queries", default=None,
        )

    @contextmanager
    def capture_sparql_queries(self) -> Iterator[list[str]]:
        queries: list[str] = []
        token = self._captured_queries.set(queries)
        try:
            yield queries
        finally:
            self._captured_queries.reset(token)

    @property
    def _auth(self) -> tuple[str, str] | None:
        if self.config.username and self.config.password:
            return (self.config.username, self.config.password)
        return None

    def _select(self, query: str) -> list[dict[str, dict[str, str]]]:
        captured_queries = self._captured_queries.get()
        if captured_queries is not None:
            captured_queries.append(query.strip())
        audit = ACTIVE.get()
        started = perf_counter() if audit is not None else None
        session = _query_session()
        session.cookies.clear()
        response = payload = rows = None
        failure = None
        try:
            response = session.post(
                self.config.query_endpoint,
                data={"query": query},
                headers={"Accept": "application/sparql-results+json"},
                auth=self._auth,
                timeout=self.config.timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
            rows = payload.get("results", {}).get("bindings", [])
            return rows
        except Exception as exc:
            failure = type(exc).__name__
            raise
        finally:
            if audit is not None:
                elapsed = perf_counter() - started
                raw = getattr(response, "content", None)
                if not isinstance(raw, bytes):
                    raw = json_bytes(payload) if payload is not None else None
                body = audit.content(raw, "sparql-response") if raw is not None else None
                status = getattr(response, "status_code", None)
                audit.queries.append(audit.emit(
                    "sparql_query", sparql=query, response=body,
                    endpoint=graphdb_endpoint_provenance(self.config.query_endpoint),
                    transport_timeout_seconds=self.config.timeout_seconds,
                    duration_seconds=elapsed, http_status=status if isinstance(status, int) else None,
                    row_count=len(rows) if isinstance(rows, list) else None,
                    status="failed" if failure else "completed" if rows else "empty",
                    error_type=failure,
                    redirects=[item.status_code for item in (getattr(response, "history", None) or [])
                               if hasattr(item, "status_code")],
                ))

    def _read_rows(self, query: str, purpose: str, **parameters: Any):
        audit = ACTIVE.get()
        before = len(audit.queries) if audit is not None else 0
        with audit_scope(purpose=purpose, parameters=parameters):
            rows = self._select(query)
        query_id = audit.queries[-1] if audit is not None and len(audit.queries) > before else None
        return rows, query_id

    def require_sinapi_classes(self) -> dict[str, str]:
        try:
            classes = self.list_sinapi_classes()
        except (requests.RequestException, ValueError) as exc:
            raise GraphDBPreflightError(
                f"Falha ao consultar as classes SINAPI no GraphDB ({type(exc).__name__})."
            ) from None
        if not classes:
            raise GraphDBPreflightError("O repositório GraphDB não retornou classes SINAPI.")
        return classes

    def snapshot_provenance(self, allowed_sinapi_classes: list[str] | None = None) -> dict[str, Any]:
        """Fingerprint one export of the queryable RDF dataset before a batch."""
        endpoint = self.config.query_endpoint
        try:
            url = urlsplit(endpoint)
            path = url.path.rstrip("/")
            parent, _, repository = path.rpartition("/")
            if (
                url.scheme not in {"http", "https"} or not url.netloc
                or not parent.endswith("/repositories") or not repository
            ):
                raise ValueError("invalid repository endpoint")
            provenance = graphdb_endpoint_provenance(endpoint)
        except ValueError:
            raise GraphDBPreflightError(
                "Informe um endpoint GraphDB no formato http(s)://host/repositories/id."
            ) from None
        classes = self.require_sinapi_classes()
        unknown = sorted({code.strip().upper() for code in allowed_sinapi_classes or []} - {""} - classes.keys())
        if unknown:
            raise GraphDBPreflightError(f"Classes SINAPI ausentes no GraphDB: {', '.join(unknown)}.")
        statements_endpoint = urlunsplit((url.scheme, url.netloc, path + "/statements", url.query, ""))
        try:
            with requests.get(
                statements_endpoint,
                params={"infer": "true"},
                headers={"Accept": "application/n-quads"},
                auth=self._auth,
                timeout=self.config.timeout_seconds,
                stream=True,
            ) as response:
                response.raise_for_status()
                content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
                if content_type != "application/n-quads":
                    raise GraphDBPreflightError("O GraphDB não retornou uma exportação N-Quads.")
                statements = [line for line in response.iter_lines() if line.strip()]
        except requests.RequestException as exc:
            raise GraphDBPreflightError(
                f"Falha ao exportar o snapshot do GraphDB ({type(exc).__name__})."
            ) from None
        if not statements:
            raise GraphDBPreflightError("O GraphDB retornou uma exportação N-Quads vazia.")
        statements.sort()
        digest = hashlib.sha256()
        for statement in statements:
            digest.update(statement)
            digest.update(b"\n")
        identity = provenance | {
            "kg_snapshot_status": "observed_at_preflight",
            "kg_snapshot_sha256": digest.hexdigest(),
            "kg_snapshot_statements": len(statements),
            "kg_snapshot_digest_method": "rdf4j-nquads-infer-true-sorted-lines-v1",
        }
        audit = ACTIVE.get()
        if audit is not None:
            archive = audit.content(b"\n".join(statements) + b"\n", "observed-inferred-nquads")
            audit.emit("graph_snapshot", identity=identity, snapshot=archive, infer=True,
                       request="rdf4j_statements_export", media_type="application/n-quads")
        return identity

    @staticmethod
    def _value(row: dict[str, dict[str, str]], key: str) -> str:
        return row.get(key, {}).get("value", "")

    @staticmethod
    def _sparql_literal(value: str) -> str:
        return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")

    def _requested_attribute_pairs(self, attributes: dict[str, Any]) -> list[tuple[str, str]]:
        return [
            (slugify(key), self._sparql_literal(str(value)))
            for key, value in attributes.items()
            if value not in (None, "") and str(value).lower() != "n/a"
        ]

    @staticmethod
    def _values_block(pairs: list[tuple[str, str]]) -> str:
        rows = "\n".join(
            f'    (kg:{attr_pred} "{value_label}")'
            for attr_pred, value_label in pairs
        )
        return f"VALUES (?requestedAttrPred ?requestedValueLabel) {{\n{rows}\n  }}"

    def classification_context(self) -> str:
        return "\n".join(
            f"{caderno}: {', '.join(componentes)}"
            for caderno, componentes in self.classification_entries().items()
        )

    def classification_entries(self) -> dict[str, list[str]]:
        query = f"""
PREFIX kg: <{KG_NS}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?cadernoId ?componentLabel
WHERE {{
  ?caderno rdf:type kg:CadernoTecnico ;
           kg:cadernoId ?cadernoId ;
           kg:possuiComponente ?component .
  ?component rdfs:label ?componentLabel .
}}
ORDER BY ?cadernoId ?componentLabel
"""
        grouped: dict[str, set[str]] = {}
        for row in self._read_rows(query, "classification_entries")[0]:
            caderno = self._value(row, "cadernoId")
            component = self._value(row, "componentLabel")
            if caderno and component:
                grouped.setdefault(caderno, set()).add(component)
        return {
            caderno: sorted(componentes)
            for caderno, componentes in sorted(grouped.items())
        }

    def list_cadernos(self) -> list[str]:
        query = f"""
PREFIX kg: <{KG_NS}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

SELECT DISTINCT ?cadernoId
WHERE {{
  ?caderno rdf:type kg:CadernoTecnico ;
           kg:cadernoId ?cadernoId .
}}
ORDER BY ?cadernoId
"""
        return [
            caderno
            for row in self._read_rows(query, "list_cadernos")[0]
            if (caderno := self._value(row, "cadernoId"))
        ]

    def get_caderno_scope(self, caderno: str) -> str:
        caderno_uri = f"{BASE_IRI}resource/caderno/{caderno_id(caderno)}"
        query = f"""
PREFIX kg: <{KG_NS}>

SELECT ?scope
WHERE {{
  <{caderno_uri}> kg:escopoCaderno ?scope .
}}
LIMIT 1
"""
        for row in self._read_rows(query, "get_caderno_scope", caderno=caderno, server_limit=1)[0]:
            return self._value(row, "scope")
        return ""

    def list_sinapi_classes(self) -> dict[str, str]:
        query = f"""
PREFIX kg: <{KG_NS}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

SELECT ?code ?description ?scope
WHERE {{
  ?classe rdf:type kg:ClasseSinapi ;
           kg:classeSinapiCodigo ?code .
  OPTIONAL {{ ?classe kg:classeSinapiDescricao ?description . }}
  OPTIONAL {{ ?classe kg:escopoClasseSinapi ?scope . }}
}}
ORDER BY ?code
"""
        classes: dict[str, str] = {}
        for row in self._read_rows(query, "list_sinapi_classes")[0]:
            code = self._value(row, "code")
            if code:
                classes.setdefault(
                    code,
                    self._format_class_description(
                        self._value(row, "description"),
                        self._value(row, "scope"),
                    ),
                )
        return classes

    @staticmethod
    def _format_class_description(description: str, scope: str) -> str:
        description = description.strip()
        scope = scope.strip()
        if description and scope:
            return f"{description}\n  Escopo: {scope}"
        return description or scope

    def list_cadernos_by_sinapi_class(self, classe_codigo: str) -> list[str]:
        classe_lit = self._sparql_literal(classe_codigo)
        query = f"""
PREFIX kg: <{KG_NS}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

SELECT DISTINCT ?cadernoId
WHERE {{
  ?caderno rdf:type kg:CadernoTecnico ;
           kg:cadernoId ?cadernoId .
  ?caderno kg:pertenceAClasseSinapi ?classe .
  ?classe kg:classeSinapiCodigo ?code .
  FILTER(STR(?code) = "{classe_lit}")
}}
ORDER BY ?cadernoId
"""
        return [
            caderno
            for row in self._read_rows(query, "list_cadernos_by_sinapi_class", classe=classe_codigo)[0]
            if (caderno := self._value(row, "cadernoId"))
        ]

    def list_functional_groups(self, classe_codigo: str | None = None) -> list[dict[str, Any]]:
        filter_block = ""
        if classe_codigo:
            classe_lit = self._sparql_literal(classe_codigo)
            filter_block = f'  FILTER(STR(?classe) = "{classe_lit}")'
        query = f"""
PREFIX kg: <{KG_NS}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

SELECT ?group ?classe ?groupId ?groupLabel ?grupoSinapi
WHERE {{
  ?group rdf:type kg:GrupoFuncional ;
         kg:classeSinapiCodigo ?classe ;
         kg:grupoFuncionalId ?groupId ;
         kg:grupoFuncionalLabel ?groupLabel .
  OPTIONAL {{ ?group kg:agrupaGrupoSinapi ?grupoSinapi . }}
{filter_block}
}}
ORDER BY ?classe ?groupId ?grupoSinapi
"""
        grouped: dict[tuple[str, str], dict[str, Any]] = {}
        for row in self._read_rows(query, "list_functional_groups", classe=classe_codigo)[0]:
            classe = self._value(row, "classe")
            group_id = self._value(row, "groupId")
            if not classe or not group_id:
                continue
            item = grouped.setdefault(
                (classe, group_id),
                {
                    "classe": classe,
                    "grupo_funcional_id": group_id,
                    "grupo_funcional_label": self._value(row, "groupLabel"),
                    "grupos_sinapi": set(),
                    "uri": self._value(row, "group"),
                },
            )
            grupo_sinapi = self._value(row, "grupoSinapi")
            if grupo_sinapi:
                item["grupos_sinapi"].add(grupo_sinapi)
        return [
            {
                **item,
                "grupos_sinapi": sorted(item["grupos_sinapi"]),
            }
            for item in sorted(grouped.values(), key=lambda value: (value["classe"], value["grupo_funcional_id"]))
        ]

    def classification_context_by_sinapi_class(self, classe_codigo: str) -> str:
        grouped: dict[str, set[str]] = {}
        for entry in self.component_entries_by_sinapi_class(classe_codigo):
            grouped.setdefault(entry["caderno"], set()).add(entry["componente"])
        return "\n".join(
            f"{caderno}: {', '.join(sorted(componentes))}"
            for caderno, componentes in sorted(grouped.items())
        )

    def component_entries_by_sinapi_class(self, classe_codigo: str) -> list[dict[str, str]]:
        classe_lit = self._sparql_literal(classe_codigo)
        query = f"""
PREFIX kg: <{KG_NS}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?cadernoId (SAMPLE(STR(?label)) AS ?componentLabel)
WHERE {{
  ?caderno rdf:type kg:CadernoTecnico ;
           kg:cadernoId ?cadernoId .

  ?component rdf:type kg:Componente ;
             kg:pertenceAoCaderno ?caderno ;
             kg:normalizadoComo ?normalized .
  ?normalized rdf:type kg:NormalizedComponent ;
             kg:pertenceAClasseSinapi ?classe ;
             rdfs:label ?label .
  ?classe kg:classeSinapiCodigo ?code .
  FILTER(STR(?code) = "{classe_lit}")
}}
GROUP BY ?cadernoId ?normalized
ORDER BY ?cadernoId ?componentLabel
"""
        entries: list[dict[str, str]] = []
        for row in self._read_rows(query, "component_entries_by_sinapi_class", classe=classe_codigo)[0]:
            caderno = self._value(row, "cadernoId")
            component = self._value(row, "componentLabel")
            if caderno and component:
                entries.append(
                    {
                        "classe": classe_codigo,
                        "caderno": caderno,
                        "componente": component,
                    }
                )
        return entries

    def component_entries_by_functional_group(self, grupo_funcional_id: str | None) -> list[dict[str, str]]:
        group_filter = ""
        if grupo_funcional_id is not None:
            group_lit = self._sparql_literal(grupo_funcional_id)
            group_filter = f'FILTER(STR(?groupId) = "{group_lit}")'
        query = f"""
PREFIX kg: <{KG_NS}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?classe ?groupId ?groupLabel ?cadernoId (SAMPLE(STR(?label)) AS ?componentLabel)
WHERE {{
  ?group rdf:type kg:GrupoFuncional ;
         kg:classeSinapiCodigo ?classe ;
         kg:grupoFuncionalId ?groupId ;
         kg:grupoFuncionalLabel ?groupLabel .
  {group_filter}

  ?service rdf:type kg:ServicoSinapi ;
           kg:pertenceAGrupoFuncional ?group ;
           kg:pertenceAoCaderno ?caderno ;
           kg:COMPONENTE ?component .
  ?component kg:normalizadoComo ?normalized .
  ?caderno kg:cadernoId ?cadernoId .
  ?normalized rdfs:label ?label .
}}
GROUP BY ?classe ?groupId ?groupLabel ?cadernoId ?normalized
ORDER BY ?classe ?cadernoId ?componentLabel
"""
        entries: list[dict[str, str]] = []
        for row in self._read_rows(query, "component_entries_by_functional_group", grupo_funcional_id=grupo_funcional_id)[0]:
            caderno = self._value(row, "cadernoId")
            component = self._value(row, "componentLabel")
            if caderno and component:
                entries.append(
                    {
                        "classe": self._value(row, "classe"),
                        "grupo_funcional_id": self._value(row, "groupId"),
                        "grupo_funcional_label": self._value(row, "groupLabel"),
                        "caderno": caderno,
                        "componente": component,
                    }
                )
        return entries

    def list_components(self, caderno: str) -> list[str]:
        caderno_lit = self._sparql_literal(caderno)
        query = f"""
PREFIX kg: <{KG_NS}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT DISTINCT ?componentLabel
WHERE {{
  ?caderno rdf:type kg:CadernoTecnico ;
           kg:cadernoId ?cadernoId .
  FILTER(STR(?cadernoId) = "{caderno_lit}")

  ?component rdf:type kg:NormalizedComponent ;
             kg:pertenceAoCaderno ?caderno .
  ?component rdfs:label ?componentLabel .
}}
ORDER BY ?componentLabel
"""
        return [
            component
            for row in self._read_rows(query, "list_components", caderno=caderno)[0]
            if (component := self._value(row, "componentLabel"))
        ]

    def original_components_for_normalized(self, caderno: str, componente: str) -> list[str]:
        caderno_lit = self._sparql_literal(caderno)
        componente_lit = self._sparql_literal(componente)
        query = f"""
PREFIX kg: <{KG_NS}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT DISTINCT ?componentLabel
WHERE {{
  ?caderno rdf:type kg:CadernoTecnico ;
           kg:cadernoId ?cadernoId .
  FILTER(STR(?cadernoId) = "{caderno_lit}")

  ?normalized rdf:type kg:NormalizedComponent ;
              kg:pertenceAoCaderno ?caderno ;
              rdfs:label ?normalizedLabel .
  FILTER(UCASE(STR(?normalizedLabel)) = UCASE("{componente_lit}"))

  ?component rdf:type kg:Componente ;
             kg:normalizadoComo ?normalized ;
             rdfs:label ?componentLabel .
}}
ORDER BY ?componentLabel
"""
        rows, query_id = self._read_rows(query, "expand_normalized_component", caderno=caderno,
                                        componente_normalizado=componente)
        originals = [
            component
            for row in rows
            if (component := self._value(row, "componentLabel"))
        ]
        employed = originals or [componente]
        audit = ACTIVE.get()
        if audit is not None:
            audit.emit("component_expansion", query_id=query_id, caderno=caderno,
                       normalized_component=componente, graph_labels=originals,
                       searched_labels=employed, fallback=None if originals else "normalized_label")
        return employed

    def get_component_attributes(self, caderno: str, componente: str) -> dict[str, list[str]]:
        combinations = self.get_component_attribute_combinations(caderno, componente)
        result: dict[str, set[str]] = {}
        for attrs in combinations:
            for attr, value in attrs.items():
                result.setdefault(attr, set()).add(value)
        return {key: sorted(values) for key, values in sorted(result.items())}

    def get_component_attribute_combinations(
        self,
        caderno: str,
        componente: str,
        *,
        functional_group_id: str | None = None,
    ) -> list[dict[str, str]]:
        caderno_lit = self._sparql_literal(caderno)
        componente_lit = self._sparql_literal(componente)
        group_filter = ""
        if functional_group_id:
            group_lit = self._sparql_literal(functional_group_id)
            group_filter = f"""
  ?service kg:pertenceAGrupoFuncional ?group .
  ?group kg:grupoFuncionalId ?groupId .
  FILTER(STR(?groupId) = "{group_lit}")
"""
        query = f"""
PREFIX kg: <{KG_NS}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?service ?attrPred ?valueLabel
WHERE {{
  ?caderno rdf:type kg:CadernoTecnico ;
           kg:cadernoId ?cadernoId .
  FILTER(STR(?cadernoId) = "{caderno_lit}")

  ?normalized rdf:type kg:NormalizedComponent ;
              kg:pertenceAoCaderno ?caderno ;
              rdfs:label ?normalizedLabel .
  FILTER(UCASE(STR(?normalizedLabel)) = UCASE("{componente_lit}"))

  ?component rdf:type kg:Componente ;
             kg:normalizadoComo ?normalized .

  ?service rdf:type kg:ServicoSinapi ;
           kg:pertenceAoCaderno ?caderno ;
           kg:COMPONENTE ?component ;
           ?attrPred ?value .
  {group_filter}
  FILTER(STRSTARTS(STR(?attrPred), "{KG_NS}"))
  FILTER(?attrPred NOT IN (
    kg:codigoSinapi,
    kg:descricao,
    kg:paginaPdf,
    kg:imagem,
    kg:classeSinapiCodigo,
    kg:fonteSinapi,
    kg:macroclasseSinapi,
    kg:macroclasseSinapiDescricao,
    kg:grupoSinapi,
    kg:grupoFuncionalId,
    kg:grupoFuncionalLabel,
    kg:agrupaGrupoSinapi,
    kg:numeroRevisaoSinapi,
    kg:itemComposicaoDescricao,
    kg:normalizedComponentId,
    kg:COMPONENTE,
    kg:normalizadoComo,
    kg:pertenceAoCaderno,
    kg:pertenceAClasseSinapi,
    kg:pertenceAGrupoFuncional
  ))
  ?value rdfs:label ?valueLabel .
}}
ORDER BY ?service ?attrPred ?valueLabel
"""
        rows, query_id = self._read_rows(query, "attribute_combinations", caderno=caderno,
                                        componente_normalizado=componente, grupo_funcional_id=functional_group_id)
        audit = ACTIVE.get()
        grouped: dict[str, dict[str, str]] = {}
        overwrites = []
        for position, row in enumerate(rows):
            service = self._value(row, "service")
            attr_pred = self._value(row, "attrPred")
            value = self._value(row, "valueLabel")
            if service and attr_pred and value:
                attr = attr_pred.replace(KG_NS, "")
                attributes = grouped.setdefault(service, {})
                if audit is not None and attr in attributes:
                    overwrites.append({"row_position": position, "service": service, "attribute": attr,
                                       "previous": attributes[attr], "retained": value})
                attributes[attr] = value

        seen: set[tuple[tuple[str, str], ...]] = set()
        unique: list[dict[str, str]] = []
        for attrs in grouped.values():
            signature = tuple(sorted(attrs.items()))
            if signature in seen:
                continue
            seen.add(signature)
            unique.append(dict(sorted(attrs.items())))
        unique.sort(key=lambda item: tuple(item.items()))
        if audit is not None:
            positions = {tuple(attrs.items()): index for index, attrs in enumerate(unique)}
            audit.emit("attribute_combinations", query_id=query_id,
                       projection="last_nonempty_label_per_service_and_predicate",
                       duplicate_rule="equal_attribute_value_map", overwrites=overwrites,
                       service_to_combination={service: positions[tuple(sorted(attrs.items()))]
                                               for service, attrs in grouped.items()},
                       combinations=unique)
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
        caderno_lit = self._sparql_literal(caderno)
        componente_lit = self._sparql_literal(componente)
        requested_pairs = self._requested_attribute_pairs(attributes)
        if requested_pairs:
            values_block = self._values_block(requested_pairs)
            score_block = f"""
  OPTIONAL {{
    SELECT ?service (COUNT(DISTINCT ?matchedAttrPredForScore) AS ?matchCount)
    WHERE {{
  {values_block}
      ?service ?requestedAttrPred ?matchedValueForScore .
      ?matchedValueForScore rdfs:label ?matchedValueLabelForScore .
      FILTER(UCASE(STR(?matchedValueLabelForScore)) = UCASE(?requestedValueLabel))
      BIND(?requestedAttrPred AS ?matchedAttrPredForScore)
    }}
    GROUP BY ?service
  }}
  BIND(COALESCE(?matchCount, 0) AS ?score)

  OPTIONAL {{
  {values_block}
    ?service ?requestedAttrPred ?matchedValue .
    ?matchedValue rdfs:label ?matchedValueLabel .
    FILTER(UCASE(STR(?matchedValueLabel)) = UCASE(?requestedValueLabel))
    BIND(?requestedAttrPred AS ?matchedAttrPred)
  }}
"""
        else:
            score_block = """
  BIND(0 AS ?score)
"""
        if functional_group_id:
            group_lit = self._sparql_literal(functional_group_id)
            functional_group_block = f"""
  ?service kg:pertenceAGrupoFuncional ?functionalGroup .
  ?functionalGroup kg:grupoFuncionalId ?functionalGroupId .
  FILTER(STR(?functionalGroupId) = "{group_lit}")
  OPTIONAL {{ ?functionalGroup kg:grupoFuncionalLabel ?functionalGroupLabel . }}
"""
        else:
            functional_group_block = """
  OPTIONAL {
    ?service kg:pertenceAGrupoFuncional ?functionalGroup .
    ?functionalGroup kg:grupoFuncionalId ?functionalGroupId .
    OPTIONAL { ?functionalGroup kg:grupoFuncionalLabel ?functionalGroupLabel . }
  }
"""
        query = f"""
PREFIX kg: <{KG_NS}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?service ?code ?desc ?componentLabel ?grupoSinapi ?functionalGroupId ?functionalGroupLabel ?compositionItem ?attrPred ?value ?valueLabel ?matchedAttrPred ?matchedValueLabel ?score
WHERE {{
  ?caderno rdf:type kg:CadernoTecnico ;
           kg:cadernoId ?cadernoId .
  FILTER(STR(?cadernoId) = "{caderno_lit}")

  ?component rdf:type kg:Componente ;
             kg:pertenceAoCaderno ?caderno ;
             rdfs:label ?componentLabel .
  FILTER(UCASE(STR(?componentLabel)) = UCASE("{componente_lit}"))

  ?service rdf:type kg:ServicoSinapi ;
           kg:pertenceAoCaderno ?caderno ;
           kg:COMPONENTE ?component ;
           kg:codigoSinapi ?code .
  OPTIONAL {{ ?service kg:descricao ?desc . }}
  OPTIONAL {{ ?service kg:grupoSinapi ?grupoSinapi . }}
{functional_group_block}
  OPTIONAL {{ ?service kg:itemComposicaoDescricao ?compositionItem . }}
{score_block}
  OPTIONAL {{
    ?service ?attrPred ?value .
    FILTER(STRSTARTS(STR(?attrPred), "{KG_NS}"))
    FILTER(?attrPred NOT IN (
      kg:codigoSinapi,
      kg:descricao,
      kg:paginaPdf,
      kg:imagem,
      kg:classeSinapiCodigo,
      kg:fonteSinapi,
      kg:macroclasseSinapi,
      kg:macroclasseSinapiDescricao,
      kg:grupoSinapi,
      kg:grupoFuncionalId,
      kg:grupoFuncionalLabel,
      kg:agrupaGrupoSinapi,
      kg:numeroRevisaoSinapi,
      kg:itemComposicaoDescricao,
      kg:normalizedComponentId,
      kg:COMPONENTE,
      kg:normalizadoComo,
      kg:pertenceAoCaderno,
      kg:pertenceAClasseSinapi,
      kg:pertenceAGrupoFuncional
    ))
    OPTIONAL {{ ?value rdfs:label ?valueLabel . }}
  }}
}}
ORDER BY DESC(?score) ?code ?desc ?attrPred ?valueLabel
"""
        self.last_sparql_query = query.strip()
        grouped: dict[str, dict[str, Any]] = {}
        rows, query_id = self._read_rows(
            query, "search_services", caderno=caderno, componente_original=componente,
            grupo_funcional_id=functional_group_id, requested_attributes=attributes,
            sparql_requested_pairs=requested_pairs, python_limit=limit, server_limit=None,
        )
        for row in rows:
            service_uri = self._value(row, "service")
            code = self._value(row, "code")
            if not service_uri or not code:
                continue
            item = grouped.setdefault(
                service_uri,
                {
                    "codigo_sinapi": code,
                    "descricao": self._value(row, "desc"),
                    "caderno": caderno,
                    "componente": self._value(row, "componentLabel") or componente,
                    "grupo_sinapi": self._value(row, "grupoSinapi") or None,
                    "grupo_funcional_id": self._value(row, "functionalGroupId") or None,
                    "grupo_funcional_label": self._value(row, "functionalGroupLabel") or None,
                    "attributes": {},
                    "attribute_evidence": {},
                    "matched_attributes": {},
                    "composition_items": set(),
                    "score": int(self._value(row, "score") or 0),
                },
            )
            score = int(self._value(row, "score") or 0)
            item["score"] = max(item["score"], score)

            attr_pred = self._value(row, "attrPred")
            value_label = self._value(row, "valueLabel")
            if attr_pred:
                attr_name = attr_pred.replace(KG_NS, "")
                if attr_name not in STRUCTURAL_PREDICATES:
                    if value_label:
                        item["attributes"][attr_name] = value_label
                    evidence_value = row.get("valueLabel", row.get("value"))
                    if evidence_value is not None:
                        item["attribute_evidence"].setdefault(attr_name, set()).add(
                            evidence_value["value"]
                        )

            composition_item = self._value(row, "compositionItem")
            if composition_item:
                item["composition_items"].add(composition_item)

            matched_attr_pred = self._value(row, "matchedAttrPred")
            matched_value_label = self._value(row, "matchedValueLabel")
            if matched_attr_pred and matched_value_label:
                matched_attr_name = matched_attr_pred.replace(KG_NS, "")
                item["matched_attributes"][matched_attr_name] = matched_value_label

        candidates = [
            ServiceCandidate(
                codigo_sinapi=item["codigo_sinapi"],
                descricao=item["descricao"],
                caderno=item["caderno"],
                componente=item["componente"],
                grupo_sinapi=item["grupo_sinapi"],
                grupo_funcional_id=item["grupo_funcional_id"],
                grupo_funcional_label=item["grupo_funcional_label"],
                attributes=item["attributes"],
                matched_attributes=item["matched_attributes"],
                composition_items=sorted(item["composition_items"]),
                score=item["score"],
                kg_uri=service_uri,
                attribute_evidence={
                    name: sorted(values)
                    for name, values in sorted(item["attribute_evidence"].items())
                },
            )
            for service_uri, item in grouped.items()
        ]
        audit = ACTIVE.get()
        if audit is not None:
            materialized = audit.content(json_bytes([item.model_dump() for item in candidates]), "service-candidates")
            before_order = [audit.occurrence(item, f"{query_id}:{index}" if query_id else None)
                            for index, item in enumerate(candidates)]
        candidates.sort(key=lambda item: (-item.score, item.codigo_sinapi, item.descricao))
        offered = candidates[:limit]
        if audit is not None:
            before_limit = [audit.occurrence(item) for item in candidates]
            audit.emit(
                "candidate_search", query_id=query_id, occurrence_order=before_order,
                materialized=materialized, before_limit=before_limit,
                retained=before_limit[:limit], discarded=before_limit[limit:] if limit is not None else [],
                limit=limit, applied_in="python", server_limit=None,
                sort=["score_desc", "codigo_sinapi_asc", "descricao_asc", "stable_input_order"],
                scoring="max_graphdb_score_per_service_uri", scalar_attributes="last_nonempty_label",
                matched_attributes="last_nonempty_matched_label", missing_score=0,
                evidence="all_distinct_labels_or_unlabeled_rdf_values",
            )
        return offered
