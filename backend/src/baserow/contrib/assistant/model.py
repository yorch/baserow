from django.conf import settings

from pydantic_ai.models import Model

from baserow.core.ai_provider.constants import AI_PROVIDER_FEATURE_KUMA
from baserow.core.ai_provider.registries import ai_provider_model_feature_type_registry
from baserow.core.generative_ai.model_profiles import ORCHESTRATOR, TITLE
from baserow.core.generative_ai.registries import generative_ai_model_type_registry
from baserow.core.models import Workspace

from .ai_provider_feature_types import AssistantModel
from .constants import MODEL_SOURCE_DISABLED
from .exceptions import (
    AssistantConfiguredModelNotAvailableError,
    AssistantModelDisabledError,
    AssistantModelNotSupportedError,
)


def get_assistant_model(workspace: Workspace) -> AssistantModel:
    """
    :param workspace: The workspace of the chat.
    :return: The model that serves the assistant there.
    :raises AssistantModelDisabledError: When the assistant is turned off there.
    :raises AssistantConfiguredModelNotAvailableError: When the selected model, or
        any model, can't serve the workspace.
    :raises AssistantModelNotSupportedError: When the model can't call tools.
    """

    feature_type = ai_provider_model_feature_type_registry.get(AI_PROVIDER_FEATURE_KUMA)
    model, source = feature_type.resolve_model(workspace)
    if model is None:
        if source == MODEL_SOURCE_DISABLED:
            raise AssistantModelDisabledError()
        raise AssistantConfiguredModelNotAvailableError()
    if not model.tools_supported:
        raise AssistantModelNotSupportedError()
    try:
        generative_ai_model_type_registry.get(model.provider_type)
    except generative_ai_model_type_registry.does_not_exist_exception_class:
        raise AssistantConfiguredModelNotAvailableError() from None
    return model


def create_model(
    workspace: Workspace, assistant_model: AssistantModel, role: str = ORCHESTRATOR
) -> tuple[Model, dict]:
    """
    Build the model and its request settings. Call it outside the event loop: it
    reads the provider's settings from the database.

    :param workspace: The workspace of the chat.
    :param assistant_model: What ``get_assistant_model`` resolved.
    :param role: The task the model performs, which sets its request defaults.
    :return: The model, not entered yet, and its settings.
    """

    model_type = generative_ai_model_type_registry.get(assistant_model.provider_type)
    identifier = assistant_model.model_identifier
    resolved = model_type.resolve_model_settings(identifier, workspace)
    model = model_type.get_ai_model(identifier, workspace, resolved.settings)
    model_settings = model_type.get_model_settings(identifier, role)
    temperature = settings.BASEROW_ASSISTANT_LLM_TEMPERATURE
    if temperature is None and role != TITLE:
        temperature = model_settings.get("temperature")
    model_settings.update(model_type.prepare_model_settings(identifier, temperature))
    return model, model_type.sanitize_model_settings(identifier, model_settings)
