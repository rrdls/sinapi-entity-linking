"""Diagnostic output and local auditing, separate from functional decisions."""

from collections.abc import Iterable
from contextvars import ContextVar
import re
from typing import Annotated, Any, Literal, get_args, get_origin
from uuid import uuid4

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, WithJsonSchema, create_model


APPROVED_PROFILE = "campos-descritivos-20261229"
CAMPAIGN_PROMPT_PROFILE = None
FINAL_JUSTIFICATION_INSTRUCTION = (
    "Em justificativa_geral, explique a decisão em até duas frases. "
    "Se selecionar uma composição, indique a principal informação técnica que sustentou a escolha. "
    "Em caso de abstenção, indique o principal motivo da abstenção."
)
CHOICE_REASON = "Indique o principal motivo técnico para selecionar esta alternativa."
EMPTY_REASON = "Se nenhuma alternativa foi selecionada, indique o principal motivo. Caso contrário, retorne null."
MISSING_INFORMATION = "Liste apenas as informações técnicas ausentes que limitaram a decisão. Se nenhuma foi identificada, use []."
NON_SELECTION_REASONS = (
    "Registre as alternativas que você considerou e deixou de selecionar quando houver um motivo técnico identificável. "
    "Agrupe as que compartilham o mesmo motivo. Se não houver nenhuma, use []."
)


class DiagnosticModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AlternativeAssessment(DiagnosticModel):
    referencias: list[list[str]] = Field(description="Identificadores exatos das alternativas que compartilham o motivo")
    categoria: Literal[
        "contradicao_tecnica", "objeto_ou_atividade_divergente",
        "informacao_insuficiente", "igualmente_compativeis",
        "menos_diretamente_sustentada", "outro", "nao_individualizada",
    ]
    motivo: str
    evidencias: list[str]


class SelectionDiagnostic(DiagnosticModel):
    justificativa: str
    informacoes_ausentes: list[str]
    avaliacoes: list[AlternativeAssessment]


class DescriptiveSelectionDiagnostic(DiagnosticModel):
    model_config = ConfigDict(title="SelectionDiagnostic")
    motivo_da_selecao_vazia: str | None = Field(description=EMPTY_REASON)
    informacoes_ausentes: list[str] = Field(description=MISSING_INFORMATION)
    motivos_de_nao_selecao: list[AlternativeAssessment] = Field(description=NON_SELECTION_REASONS)


class AttributeEvidence(DiagnosticModel):
    atributo: str
    valor: str | None
    trecho: str | None
    origem: Literal["servico_alvo", "contexto_documental", "ambos", "indeterminada"] | None
    normalizacao_considerada: str | None


class UnmappedFeature(DiagnosticModel):
    caracteristica: str
    trecho: str | None
    origem: Literal["servico_alvo", "contexto_documental", "ambos", "indeterminada"] | None
    motivo: str | None


class AttributeDiagnostic(DiagnosticModel):
    indicacoes: list[AttributeEvidence]
    caracteristicas_sem_par_admissivel: list[UnmappedFeature]


class AuditableResult(BaseModel):
    _decision_audit: dict[str, Any] = PrivateAttr(default_factory=dict)


ACTIVE_CALL: ContextVar[dict[str, Any] | None] = ContextVar("decision_audit_call", default=None)


def record_http_attempt(
    path: str, *, status: int | None, response_id: str | None = None, reused: bool = False,
    attempt_id: str | None = None, source_call_id: str | None = None,
) -> dict[str, str]:
    call = ACTIVE_CALL.get()
    if call is None:
        return {}
    attempt_id = attempt_id or uuid4().hex
    call["http_attempts"].append({
        "attempt_id": attempt_id, "receipt": path, "status": status,
        "response_id": response_id, "reused": reused,
        **({"source_call_id": source_call_id} if source_call_id else {}),
    })
    return {"call_id": call["call_id"], "attempt_id": attempt_id}



def mark_returned_http_attempt(response: Any) -> None:
    call = ACTIVE_CALL.get()
    if call is not None and response.extensions.get("costlink_attempt_id") is not None:
        call["returned_http_attempt_id"] = response.extensions["costlink_attempt_id"]

def descriptive_selection_model(functional_schema: type[BaseModel]) -> type[BaseModel]:
    """Expose the approved choice reason while retaining the native rationale attribute."""
    models = {}
    fields = {}
    for name, info in functional_schema.model_fields.items():
        args = get_args(info.annotation)
        if not args:
            continue
        candidate = args[0]
        if not isinstance(candidate, type) or not issubclass(candidate, BaseModel) or "rationale" not in candidate.model_fields:
            continue
        if candidate not in models:
            renamed = create_model(
                candidate.__qualname__.rsplit(".", 1)[-1], __base__=candidate, __module__=candidate.__module__,
                rationale=(str | None, Field(
                    default=None, title="Motivo Da Escolha", description=CHOICE_REASON,
                    validation_alias=AliasChoices("motivo_da_escolha", "rationale"),
                    serialization_alias="motivo_da_escolha",
                )),
            )
            renamed.__name__ = candidate.__name__
            models[candidate] = renamed
        renamed = models[candidate]
        fields[name] = (list[renamed] if get_origin(info.annotation) is list else renamed | None, info)
    return create_model(functional_schema.__name__, __base__=functional_schema, **fields)


def diagnostic_schema(functional_schema: type[BaseModel], *, attributes: bool = False,
                      profile: str | None = None) -> type[BaseModel]:
    """Advertise a precise wire schema without letting diagnosis invalidate functional parsing."""
    functional_schema.model_rebuild()
    if profile == APPROVED_PROFILE:
        if attributes:
            return functional_schema
        if "candidates" in functional_schema.model_fields:
            justification = Annotated[Any, WithJsonSchema({"type": "string"})]
            return create_model(functional_schema.__name__, __base__=functional_schema,
                                justificativa_geral=(justification, None))
        functional_schema = descriptive_selection_model(functional_schema)
        kind = DescriptiveSelectionDiagnostic
    else:
        kind = AttributeDiagnostic if attributes else SelectionDiagnostic
    schema = kind.model_json_schema()
    definitions = schema.pop("$defs", {})

    def inline(value: Any) -> Any:
        if isinstance(value, list):
            return [inline(item) for item in value]
        if isinstance(value, dict):
            if "$ref" in value:
                return inline(definitions[value["$ref"].split("/")[-1]])
            return {key: inline(item) for key, item in value.items()}
        return value

    diagnostic = Annotated[Any, WithJsonSchema(inline(schema))]
    return create_model(functional_schema.__name__, __base__=functional_schema, diagnostico=(diagnostic, None))


def structured_with_diagnostics(llm: Any, schema: type[BaseModel], *, attributes: bool = False) -> Any:
    return llm.with_structured_output(
        diagnostic_schema(schema, attributes=attributes, profile=CAMPAIGN_PROMPT_PROFILE), include_raw=True,
    )


def diagnostic_prompt(prompt: str, fields: tuple[str, ...], *, attributes: bool = False) -> str:
    if CAMPAIGN_PROMPT_PROFILE == APPROVED_PROFILE:
        if attributes:
            return prompt
        if fields == ("code",):
            return (
                prompt.rstrip() + "\n\nREGISTRO DIAGNÓSTICO\n\n"
                "Preencha candidates conforme os critérios de seleção acima. " + FINAL_JUSTIFICATION_INSTRUCTION + "\n"
            )
        prefix, boundary, remainder = prompt.partition("Texto do chunk:")
        prefix = re.sub(r"(?m)^(\s*\d+\. Em )rationale\b", r"\g<1>motivo_da_escolha", prefix)
        service, header, formatting = remainder.rpartition("\nFORMATO DA RESPOSTA\n")
        before_rules, rules_header, rules = service.rpartition("\nREGRAS DE SELEÇÃO\n")
        if rules_header:
            rules = rules.replace(
                "\n12. Em rationale, explique em uma frase curta a evidência técnica que sustenta o par escolhido.",
                "\n12. Em motivo_da_escolha, explique em uma frase curta a evidência técnica que sustenta o par escolhido.",
            )
            service = before_rules + rules_header + rules
        prompt = prefix + boundary + service + header + formatting.replace(" e rationale.", " e motivo_da_escolha.")
        return (
            prompt.rstrip() + "\n\nREGISTRO DIAGNÓSTICO\n"
            "No objeto diagnostico, preencha os campos abaixo.\n"
            f"motivo_da_selecao_vazia. {EMPTY_REASON}\n"
            f"informacoes_ausentes. {MISSING_INFORMATION}\n"
            f"motivos_de_nao_selecao. {NON_SELECTION_REASONS}\n"
            f"Em referencias, use uma lista por alternativa, na ordem dos campos: {', '.join(fields)}. "
            "Use uma string vazia para identificador opcional ausente. Use os identificadores exibidos e trechos curtos "
            "como evidência, quando disponíveis. Não invente motivos nem reproduza descrições.\n"
            "Este registro é descritivo. Mantenha as regras da tarefa e os campos funcionais.\n"
        )
    if attributes:
        appendix = (
            "No campo independente diagnostico, relacione cada indicação de attributes ao valor "
            "e ao trecho disponível, indicando se a evidência vem do serviço-alvo ou do contexto documental "
            "e a equivalência ou normalização considerada, quando pertinente. "
            "Registre separadamente características reconhecidas sem par admissível e o motivo conhecido. "
            "Essas características não integram attributes. Use null para informação desconhecida."
        )
    else:
        appendix = (
            "No campo independente diagnostico, registre uma justificativa técnica de até duas frases, "
            "inclusive quando a lista de seleção estiver vazia, e as informações ausentes relevantes. "
            "Inclua alternativas consideradas e não selecionadas quando houver motivo técnico identificável. "
            "Agrupe alternativas com a mesma avaliação. "
            f"Em referencias, use uma lista por alternativa, na ordem dos campos: {', '.join(fields)}. "
            "Use uma string vazia para identificador opcional ausente. "
            "Use os identificadores exibidos e trechos curtos como evidência, quando disponíveis. "
            "Use listas vazias para itens não identificados. Não invente motivos nem reproduza descrições."
        )
    return prompt.rstrip() + "\n\nREGISTRO DIAGNÓSTICO\n" + appendix + (
        "\nEste registro é descritivo. Mantenha as regras da tarefa e os campos funcionais. "
        "Forneça apenas uma justificativa sucinta baseada na entrada, sem expor raciocínio interno detalhado.\n"
    )


def audit_of(result: Any) -> dict[str, Any]:
    return getattr(result, "_decision_audit", {})


def export_model(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    return value


def identity(value: Any, fields: tuple[str, ...]) -> tuple[str, ...]:
    value = export_model(value)
    return tuple(str(value.get(field) or "") for field in fields)


def diagnostic_references(declared, options, indicated=()):
    judged = set()
    issues = []
    declared = declared or {}
    descriptive = isinstance(declared, dict) and "motivos_de_nao_selecao" in declared
    assessments = declared.get("motivos_de_nao_selecao" if descriptive else "avaliacoes") if isinstance(declared, dict) else None
    for assessment in assessments if isinstance(assessments, list) else []:
        if not isinstance(assessment, dict) or not isinstance(assessment.get("referencias"), list):
            continue
        for reference in assessment["referencias"]:
            if not isinstance(reference, list) or any(not isinstance(part, str) for part in reference):
                continue
            key = tuple(reference)
            if key not in options:
                issues.append({"reason": "referencia_diagnostica_nao_oferecida", "reference": reference})
            elif descriptive and key in indicated:
                issues.append({"reason": "referencia_a_alternativa_indicada", "reference": reference})
            elif assessment.get("categoria") != "nao_individualizada":
                judged.add(key)
    return judged, issues


def attribute_diagnostic_issues(evidence, attributes):
    if not isinstance(evidence, dict) or not isinstance(evidence.get("indicacoes"), list):
        return []
    references = {
        (item.get("atributo"), item.get("valor")) for item in evidence["indicacoes"]
        if isinstance(item, dict) and isinstance(item.get("atributo"), str)
        and isinstance(item.get("valor"), (str, type(None)))
    }
    return [{"reason": "indicacao_sem_evidencia_diagnostica" if pair in attributes else "evidencia_sem_indicacao",
             "reference": pair} for pair in sorted(attributes ^ references, key=str)]


def summarize_selection(
    audit: dict[str, Any], offered: Iterable[Any], indicated: Iterable[Any],
    accepted: Iterable[Any], fields: tuple[str, ...],
) -> None:
    available = [identity(item, fields) for item in offered]
    proposed = [identity(item, fields) for item in indicated]
    kept = [identity(item, fields) for item in accepted]
    indicated_options = set(proposed)
    options = set(available)
    judged, issues = diagnostic_references(audit.get("diagnostic"), options, indicated_options)
    audit.setdefault("diagnostic_issues", []).extend(issues)
    audit["selection"] = {
        "identity_fields": fields,
        "offered": available,
        "indicated": proposed,
        "not_indicated": [option for option in available if option not in indicated_options],
        "accepted": kept,
        "without_individual_assessment": [option for option in available if option not in judged],
    }
    audit["functional_status"] = (
        "accepted" if kept else "rejected" if proposed else "empty_selection"
    )


def capture_parsed(audit: dict[str, Any], result: Any, raw: Any, *, attributes: bool,
                   profile: str | None = None) -> None:
    approved = profile == APPROVED_PROFILE
    data = result.model_dump(mode="json", by_alias=approved, exclude_unset=True) if isinstance(result, BaseModel) else None
    audit["structured_response"] = data
    if data is not None and audit.get("returned_http_attempt_id"):
        audit["interpreted_http_attempt_id"] = audit["returned_http_attempt_id"]
    if raw is not None:
        audit["sdk_response"] = export_model(raw)
    final = approved and isinstance(result, BaseModel) and "justificativa_geral" in type(result).model_fields
    if final:
        declared = {"justificativa_geral": data["justificativa_geral"]} if "justificativa_geral" in data else None
    else:
        declared = data.get("diagnostico") if data else None
    audit["diagnostic"] = declared
    audit["diagnostic_issues"] = []
    audit["functional_parse"] = "interpreted" if data is not None else "unavailable"
    if isinstance(result, AuditableResult):
        result._decision_audit = audit
    if approved:
        audit["diagnostic_profile"] = profile
        audit["diagnostic_applicable"] = not attributes
        if attributes:
            return
    if final:
        if declared is None:
            audit["diagnostic_issues"].append({"reason": "diagnostico_ausente"})
        elif not isinstance(declared["justificativa_geral"], str):
            audit["diagnostic_issues"].append({"reason": "string_type", "location": ("justificativa_geral",)})
        elif not declared["justificativa_geral"].strip():
            audit["diagnostic_issues"].append({"reason": "justificativa_geral_ausente"})
        return
    kind = DescriptiveSelectionDiagnostic if approved else AttributeDiagnostic if attributes else SelectionDiagnostic
    if declared is None:
        audit["diagnostic_issues"].append({"reason": "diagnostico_ausente"})
    else:
        try:
            kind.model_validate(declared)
        except ValidationError as exc:
            audit["diagnostic_issues"].extend(
                {"reason": error["type"], "location": error["loc"]}
                for error in exc.errors(include_input=False, include_url=False)
            )
        if approved and isinstance(declared, dict):
            indications = [item for field in ("classes", "groups", "items", "component_candidates")
                           for item in data.get(field, ())]
            if data.get("group") is not None:
                indications.append(data["group"])
            if any(not str(item.get("motivo_da_escolha") or "").strip() for item in indications):
                audit["diagnostic_issues"].append({"reason": "motivo_da_escolha_ausente"})
            if "motivo_da_selecao_vazia" in declared:
                reason = declared["motivo_da_selecao_vazia"]
                if indications and reason is not None:
                    audit["diagnostic_issues"].append({"reason": "motivo_da_selecao_vazia_com_indicacao"})
                elif not indications and (not isinstance(reason, str) or not reason.strip()):
                    audit["diagnostic_issues"].append({"reason": "motivo_da_selecao_vazia_ausente"})
        elif not attributes and isinstance(declared, dict) and not str(declared.get("justificativa") or "").strip():
            audit["diagnostic_issues"].append({"reason": "justificativa_geral_ausente"})


class ValidationAudit:
    def __init__(self, rule: str, source: Any):
        self.rule = rule
        self.record = audit_of(source)
        if not self.record and isinstance(source, AuditableResult) and hasattr(source, "diagnostico"):
            capture_parsed(self.record, source, None, attributes=rule == "_validated_attributes")
        self.operations: list[dict[str, Any]] = []
        self.record.setdefault("program_checks", []).append(
            {"rule": self.rule, "operations": self.operations}
        )

    def item(
        self, original: Any, position: int, status: str, reason: str,
        *, result: Any = None, result_position: int | None = None,
    ) -> None:
        self.operations.append({
            "original": export_model(original), "original_position": position,
            "status": status, "reason": reason, "result": export_model(result),
            "result_position": result_position,
        })

    def accept(self, original: BaseModel, position: int, result: BaseModel, result_position: int) -> None:
        changed = export_model(original) != export_model(result)
        self.item(original, position, "corrected" if changed else "accepted",
                  "normalizacao_ou_associacao_catalogo" if changed else "admitido",
                  result=result, result_position=result_position)

    def limit(self, items: list[Any], last_position: int) -> None:
        for pos, item in enumerate(items[last_position + 1:], start=last_position + 1):
            self.item(item, pos, "limited", "limite_de_selecoes", result=None)

    def finish(
        self, result: Any, *, offered=(), indicated=(), accepted=(), fields=(),
    ) -> Any:
        if fields:
            summarize_selection(self.record, offered, indicated, accepted, fields)
        self.record["functional_result"] = (
            result.model_dump(mode="json", exclude={"diagnostico", "justificativa_geral"}) if isinstance(result, BaseModel) else result
        )
        self.record["diagnostic_status"] = "incomplete_or_inconsistent" if self.record.get("diagnostic_issues") else (
            "complete" if self.record.get("diagnostic") is not None else "unavailable"
        )
        if isinstance(result, AuditableResult):
            result._decision_audit = self.record
        return result


def result_audit(result: Any) -> dict[str, Any]:
    """Keep the result self-describing and leave raw messages in the trace/HTTP artifacts."""
    return {key: value for key, value in audit_of(result).items()
            if key not in {"sdk_response", "structured_response"}}


def skipped(reason: str) -> dict[str, str]:
    return {"execution_status": "not_executed", "reason": reason}


KG_STAGES = (
    "classification_sinapi_class", "functional_group_classification",
    "caderno_classification_by_functional_group", "component_resolution_by_caderno",
    "attribute_resolution", "global_disambiguation",
)
