"""Resolve narrowly defined dimensional comparisons using catalogue evidence."""

import re
from decimal import Decimal
from fractions import Fraction
from typing import Iterable

from src.retrieval_audit import ACTIVE as RETRIEVAL_AUDIT

from .kg_store import ServiceCandidate


_NUMBER = r"[0-9]+(?:[.,][0-9]+)?"
_AREA = rf"({_NUMBER})\s*MM(?:²|2)"
_SECTION_LIMIT = re.compile(r"SE[ÇC][ÃA]O\s*≤\s*" + _AREA, re.I)
_SECTION_POINT = re.compile(_AREA, re.I)
_NOMINAL_SECTION = re.compile(r"(?<![\w.,])" + _AREA + r"(?!\w)", re.I)
_INCHES = r'(?<![\w.,/])(?:(?:(\d+)[ .-])?(\d+)/(\d+)|(\d+))\s*["”″]'
_INCH_MARK = re.compile(_INCHES)
_CATALOGUE_PAIR = re.compile(rf'\bDN\s*({_NUMBER})\s*MM\s*\(\s*{_INCHES}\s*\)', re.I)
_DIAMETER_MM = re.compile(rf"({_NUMBER})\s*MM", re.I)
_TARGET_METRIC = re.compile(rf"\bDN\s*\d|\b{_NUMBER}\s*MM\b", re.I)
_TARGET_DIMENSION_CHAIN = re.compile(r"\d\s*(?:[x×]|\bpor\b|\bou\b)\s*\d", re.I)


def _decimal(label: str) -> Decimal:
    return Decimal(label.replace(",", "."))


def cable_section_matches(candidate: ServiceCandidate, requested: str, actual: str) -> bool:
    if not candidate.descricao.upper().startswith("CABO "):
        return False
    point = _SECTION_POINT.fullmatch(requested)
    limit = _SECTION_LIMIT.fullmatch(actual)
    nominal = _NOMINAL_SECTION.findall(candidate.descricao)
    return bool(point and limit and len(nominal) == 1 and (
        0 < _decimal(point[1]) == _decimal(nominal[0]) <= _decimal(limit[1])
    ))


def _inch_value(groups: tuple[str | None, ...]) -> Fraction | None:
    whole, numerator, denominator, integer = groups
    if integer is not None:
        return Fraction(int(integer))
    if not numerator or not denominator or int(denominator) == 0:
        return None
    return int(whole or 0) + Fraction(int(numerator), int(denominator))


def explicit_target_inches(product_text: str) -> Fraction | None:
    target, separator, context = product_text.partition("\nContexto documental:\n")
    prefix = "Serviço-alvo: "
    if not separator or not target.startswith(prefix):
        return None
    target = target[len(prefix):]
    if not target or target not in context:
        return None
    if _TARGET_METRIC.search(target) or _TARGET_DIMENSION_CHAIN.search(target):
        return None
    # A second quoted measure may be a different dimension of the same item.
    matches = list(_INCH_MARK.finditer(target))
    if len(matches) != 1:
        return None
    value = _inch_value(matches[0].groups())
    return value if value and value > 0 else None


def catalogue_diameter(
    candidates: Iterable[ServiceCandidate], inches: Fraction, extracted: str
) -> str | None:
    audit = RETRIEVAL_AUDIT.get()
    current = _DIAMETER_MM.fullmatch(extracted)
    if current is None:
        if audit is not None:
            audit.emit("diameter_inference", rule="catalogue_diameter", reason="initial_label_not_in_mm",
                       original=extracted, target_inches=str(inches))
        return None
    values: dict[Decimal, str] = {}
    evidence = []
    for candidate in candidates:
        label = candidate.attributes.get("DIAMETRO", "")
        metric = _DIAMETER_MM.fullmatch(label)
        if metric is None:
            continue
        value = _decimal(metric[1])
        for pair in _CATALOGUE_PAIR.finditer(candidate.descricao):
            if _inch_value(pair.groups()[1:]) == inches and value == _decimal(pair[1]):
                values.setdefault(value, label)
                if audit is not None:
                    evidence.append({"occurrence": audit.occurrence(candidate),
                                     "description_excerpt": pair[0], "catalogue_label": label})
    corrected = None
    reason = "no_catalogue_equivalence"
    if len(values) == 1:
        value, = values
        if value != _decimal(current[1]):
            corrected = values[value]
            reason = "unique_distinct_catalogue_equivalence"
        else:
            reason = "same_as_initial_diameter"
    elif values:
        reason = "conflicting_catalogue_equivalences"
    if audit is not None:
        audit.emit("diameter_inference", rule="catalogue_diameter", reason=reason,
                   original=extracted, target_inches=str(inches), result=corrected, evidence=evidence)
    return corrected
