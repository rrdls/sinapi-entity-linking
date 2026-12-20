"""Query-independent composition evidence for functional-group context.

Exclusivity is lexical within a class/shared normalized component in the current
catalogue. It is not a universal construction-domain rule. Source codes remain
provenance and must not be included in the model-facing projection.
"""
from collections import defaultdict
from typing import Any, Iterable
from .kg_store import ServiceCandidate


def composition_evidence(candidates: Iterable[ServiceCandidate], component: str) -> list[dict[str, Any]]:
    """Aggregate all nonempty catalogue literals, preserving their source codes."""
    sources: dict[str, set[str]] = defaultdict(set)
    for candidate in candidates:
        for description in candidate.composition_items:
            if description.strip():
                sources[description].add(candidate.codigo_sinapi)
    return [dict(componente=component, descricao=text, codigos_fonte=sorted(codes))
            for text, codes in sorted(sources.items())]


def exclusive_group_subitems(
    groups: list[dict[str, Any]],
    evidence: dict[tuple[str, str], list[dict[str, Any]]],
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Keep literals owned by one group among shared components, class by class."""
    owners: dict[tuple[str, str], set[str]] = defaultdict(set)
    result = {}
    for group in groups:
        classe, gid = group['classe'], group['grupo_funcional_id']
        result[(classe, gid)] = []
        for component in group.get('componentes_associados') or []:
            owners[(classe, component)].add(gid)
    index: dict[tuple[str, str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for (classe, gid), rows in evidence.items():
        for row in rows:
            component = row['componente']
            allowed = owners.get((classe, component), set())
            if len(allowed) > 1 and gid in allowed:
                index[(classe, component, row['descricao'])][gid].update(row['codigos_fonte'])
    for (classe, component, text), links in sorted(index.items()):
        if len(links) == 1:
            gid, codes = next(iter(links.items()))
            result[(classe, gid)].append(dict(componente=component, descricao=text, codigos_fonte=sorted(codes)))
    return result
