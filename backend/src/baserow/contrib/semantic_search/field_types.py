from typing import Any

from django.conf import settings
from django.db.models import QuerySet

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.fields.registries import field_type_registry

from .registries import SemanticSearchFieldType

TEXT_FORMULA_TYPES = {"text", "char", "url"}


def get_max_text_length() -> int:
    """
    :return: The number of characters of a cell that are indexed, the rest of it
        isn't searchable.
    """

    return (
        settings.BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE
        * settings.BASEROW_SEMANTIC_SEARCH_MAX_CHUNKS_PER_CELL
    )


class TextSemanticSearchFieldType(SemanticSearchFieldType):
    """
    Indexes the text that full-text search also uses, so that every field type
    that has a search expression of text can be supported by naming it.
    """

    type = "text"

    def get_values(self, field: Field, queryset: QuerySet) -> QuerySet:
        field_type = field_type_registry.get_by_model(field)
        return queryset.annotate(
            semantic_search_value=field_type.get_search_expression(field, queryset)
        ).values_list("id", "semantic_search_value")

    def get_texts(self, field: Field, value: Any) -> list[str]:
        if value is None:
            return []
        text = str(value)[: get_max_text_length()]
        return [text] if text.strip() else []


class LongTextSemanticSearchFieldType(TextSemanticSearchFieldType):
    type = "long_text"


class URLSemanticSearchFieldType(TextSemanticSearchFieldType):
    type = "url"


class EmailSemanticSearchFieldType(TextSemanticSearchFieldType):
    type = "email"


class PhoneNumberSemanticSearchFieldType(TextSemanticSearchFieldType):
    type = "phone_number"


class FormulaSemanticSearchFieldType(TextSemanticSearchFieldType):
    """
    A formula of which the result is text, or an array of text for lookups and
    rollups, is indexed like a text field.
    """

    type = "formula"

    def is_compatible(self, field: Field) -> bool:
        formula_type = getattr(field, "formula_type", None)
        if formula_type == "array":
            formula_type = getattr(field, "array_formula_type", None)
        return formula_type in TEXT_FORMULA_TYPES


class LookupSemanticSearchFieldType(FormulaSemanticSearchFieldType):
    type = "lookup"


class RollupSemanticSearchFieldType(FormulaSemanticSearchFieldType):
    type = "rollup"


class AISemanticSearchFieldType(TextSemanticSearchFieldType):
    """The AI field is indexed when it generates text."""

    type = "ai"

    def is_compatible(self, field: Field) -> bool:
        return getattr(field, "ai_output_type", "text") == "text"
