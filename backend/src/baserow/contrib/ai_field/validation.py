from typing import TYPE_CHECKING, Optional, Union

from baserow.contrib.database.fields.formula_visitors import (
    extract_field_id_dependencies,
    get_table_field_ids,
)
from baserow.core.formula.types import BaserowFormulaObject
from baserow.core.generative_ai.exceptions import (
    MODEL_NOT_AVAILABLE_MESSAGE,
    GenerativeAITypeDoesNotExist,
)
from baserow.core.generative_ai.registries import generative_ai_model_type_registry

from .constants import AI_FIELD_PROVIDER_FEATURE

if TYPE_CHECKING:
    from .models import AIField

PROMPT_UNPARSEABLE_MESSAGE = "The prompt formula could not be parsed."
PROMPT_BROKEN_REFERENCE_MESSAGE = "The prompt references a field that no longer exists."


def get_ai_prompt_error(
    prompt: Union[str, BaserowFormulaObject, None], table_id: int
) -> Optional[str]:
    """
    Checks whether the prompt formula can be resolved.

    :param prompt: The prompt formula of the AI field.
    :param table_id: The table the AI field is in.
    :return: A message describing why the prompt is broken, None if it is fine.
    """

    if not prompt or (not isinstance(prompt, str) and not prompt.get("formula")):
        return None

    try:
        referenced_field_ids = extract_field_id_dependencies(prompt)
    except Exception:
        # Besides the formula exceptions, the generated ANTLR parser can raise other
        # errors for invalid input.
        return PROMPT_UNPARSEABLE_MESSAGE

    if referenced_field_ids - get_table_field_ids(table_id):
        return PROMPT_BROKEN_REFERENCE_MESSAGE

    return None


def get_ai_model_error(field: "AIField") -> Optional[str]:
    """
    :param field: The AI field.
    :return: The message that the selected provider or model isn't available to the
        workspace of the field, None if it is.
    """

    try:
        model_type = generative_ai_model_type_registry.get(
            field.ai_generative_ai_type or ""
        )
    except GenerativeAITypeDoesNotExist:
        return MODEL_NOT_AVAILABLE_MESSAGE

    workspace = field.table.database.workspace
    enabled_models = model_type.get_enabled_models_for_feature(
        AI_FIELD_PROVIDER_FEATURE, workspace
    )
    if field.ai_generative_ai_model not in enabled_models:
        return MODEL_NOT_AVAILABLE_MESSAGE
    return None


def get_ai_field_error(field: "AIField") -> Optional[str]:
    """
    :param field: The AI field.
    :return: What prevents the field from generating values, None if nothing does.
    """

    if not field.table_id:
        return None

    return get_ai_prompt_error(field.ai_prompt, field.table_id) or get_ai_model_error(
        field
    )
