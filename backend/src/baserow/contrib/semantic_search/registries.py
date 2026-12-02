from typing import Any, Optional

from django.db.models import QuerySet

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.fields.registries import field_type_registry
from baserow.core.registry import Instance, InstanceTypeDoesNotExist, Registry


class SemanticSearchFieldType(Instance):
    """
    Describes how the values of a field type are turned into the texts that are
    embedded. The `type` is the name of the field type it's for.
    """

    def is_compatible(self, field: Field) -> bool:
        """
        :param field: The specific field.
        :return: Whether the current value of the field is text that can be indexed.
            It can change without the type of the field, for example if the field is
            a formula of which the resulting type changes.
        """

        return True

    def get_values(self, field: Field, queryset: QuerySet) -> QuerySet:
        """
        A cheap query, because it also detects whether a value changed.

        :param field: The specific field.
        :param queryset: The rows of the table of which the values are returned.
        :return: A queryset of `(row_id, value)`, where the value is what
            `get_texts` accepts.
        """

        raise NotImplementedError

    def get_texts(self, field: Field, value: Any) -> list[str]:
        """
        :param field: The specific field.
        :param value: A value of `get_values`.
        :return: The texts of the value that are split in chunks and embedded. It's
            empty when the value has no text.
        """

        raise NotImplementedError


class SemanticSearchFieldTypeRegistry(Registry[SemanticSearchFieldType]):
    name = "semantic_search_field_type"

    def get_for_field(self, field: Field) -> Optional[SemanticSearchFieldType]:
        """
        :param field: The field, of any type.
        :return: The semantic search type of the field, or None when its type doesn't
            support semantic search or its value isn't text at the moment.
        """

        specific = field.specific
        try:
            field_type_name = field_type_registry.get_by_model(specific).type
            semantic_search_type = self.get(field_type_name)
        except InstanceTypeDoesNotExist:
            return None
        return (
            semantic_search_type
            if semantic_search_type.is_compatible(specific)
            else None
        )

    def is_supported_type(self, field: Field) -> bool:
        """
        :param field: The field, of any type.
        :return: Whether the type of the field is registered, even if its current
            value isn't text.
        """

        try:
            self.get(field_type_registry.get_by_model(field.specific).type)
        except InstanceTypeDoesNotExist:
            return False
        return True


semantic_search_field_type_registry = SemanticSearchFieldTypeRegistry()
