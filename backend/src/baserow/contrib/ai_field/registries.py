from typing import TYPE_CHECKING, Any, Dict, Optional

from baserow.contrib.database.fields.registries import FieldType, field_type_registry
from baserow.core.exceptions import (
    InstanceTypeAlreadyRegistered,
    InstanceTypeDoesNotExist,
)
from baserow.core.registry import Instance, Registry

if TYPE_CHECKING:
    from baserow.contrib.database.fields.models import SelectOption

    from .models import AIField


class AIOutputTypeDoesNotExist(InstanceTypeDoesNotExist):
    """Raised when an AI field output type that isn't registered is requested."""


class AIOutputTypeAlreadyRegistered(InstanceTypeAlreadyRegistered):
    pass


class AIFieldOutputType(Instance):
    """
    Describes what an AI field generates and how the value is stored. The AI field
    type delegates the cell related behaviour (serialization, filters, sorting, ...)
    to the Baserow field type that stores the generated values.
    """

    baserow_field_type: str
    """The type of the Baserow field type that stores and serializes the values."""

    def get_baserow_field_type(self) -> FieldType:
        return field_type_registry.get(self.baserow_field_type)

    def get_choices(self, ai_field: "AIField") -> Optional[list[str]]:
        """
        :return: The values the model must choose one of, or None when the model
            generates a free text.
        """

        return None

    def get_prompt_instructions(self, ai_field: "AIField") -> Optional[str]:
        """
        :return: Extra instructions that are appended to the resolved prompt.
        """

        return None

    def sanitize_value(self, ai_field: "AIField", value: Any) -> Any:
        """
        Makes the generated value safe to store.

        :param ai_field: The field the value is generated for, which must have the
            current settings.
        :param value: The generated value.
        :return: The value that can be stored.
        """

        return value

    def resolve_choice(
        self, value: Optional[str], ai_field: "AIField"
    ) -> Optional["SelectOption"]:
        """
        Translates the choice the model made to what is stored.

        :param value: The chosen text, or None if the model made no valid choice.
        :param ai_field: The field the value is generated for.
        :return: The stored value, None clears the cell.
        """

        return value

    def prepare_data_sync_value(
        self, value: Any, field: "AIField", metadata: Optional[Dict[str, Any]]
    ) -> Any:
        """
        Prepares a value that a data sync copies from the same type of field in
        another table.
        """

        return value


class TextAIFieldOutputType(AIFieldOutputType):
    type = "text"
    baserow_field_type = "long_text"

    def get_prompt_instructions(self, ai_field):
        if ai_field.long_text_enable_rich_text:
            return "Format with Markdown where helpful, but no tables, HTML or images."
        return None

    def sanitize_value(self, ai_field, value):
        if not ai_field.long_text_enable_rich_text or not isinstance(value, str):
            return value

        from baserow.contrib.database.fields.rich_text_utils import (
            escape_user_file_references,
            strip_user_file_urls,
        )

        return escape_user_file_references(strip_user_file_urls(value))


class ChoiceAIFieldOutputType(AIFieldOutputType):
    type = "choice"
    baserow_field_type = "single_select"

    def get_choices(self, ai_field):
        return [option.value for option in ai_field.select_options.all()]

    def resolve_choice(self, value, ai_field):
        if value is None:
            return None
        return next(
            (
                option
                for option in ai_field.select_options.all()
                if option.value == value
            ),
            None,
        )

    def prepare_data_sync_value(self, value, field, metadata):
        if value is None:
            return None
        mapping = (metadata or {}).get("select_options_mapping") or {}
        return mapping.get(str(value))


class AIFieldOutputTypeRegistry(Registry[AIFieldOutputType]):
    name = "ai_field_output"
    does_not_exist_exception_class = AIOutputTypeDoesNotExist
    already_registered_exception_class = AIOutputTypeAlreadyRegistered


ai_field_output_registry = AIFieldOutputTypeRegistry()
