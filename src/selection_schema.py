"""Expose the options of closed selections in the response schema."""

from collections.abc import Iterable

from pydantic import BaseModel, create_model


def closed_selection_schema(
    result_model: type[BaseModel],
    candidate_model: type[BaseModel],
    **options: Iterable[str],
) -> type[BaseModel]:
    """Constrain generation while preserving local validation of each item."""
    choices = {field: sorted(set(values) - {""}) for field, values in options.items()}
    if not any(choices.values()):
        return result_model

    class ClosedCandidate(candidate_model):
        @classmethod
        def __get_pydantic_json_schema__(cls, core_schema, handler):
            schema = handler.resolve_ref_schema(handler(core_schema))
            for field, values in choices.items():
                if not values:
                    continue
                property_schema = schema["properties"][field]
                for alternative in property_schema.get("anyOf", [property_schema]):
                    if alternative.get("type") == "string":
                        alternative["enum"] = values
            return schema

    # Only the candidate schema changes. Cardinality, response names and local
    # parsing retain the original contract, including nullable fields.
    ClosedCandidate.__name__ = candidate_model.__name__
    fields = {}
    for name, info in result_model.model_fields.items():
        if info.annotation == list[candidate_model]:
            fields[name] = (list[ClosedCandidate], info)
        elif info.annotation == (candidate_model | None):
            fields[name] = (ClosedCandidate | None, info)

    return create_model(result_model.__name__, __base__=result_model, **fields)
