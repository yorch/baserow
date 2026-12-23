from dataclasses import dataclass

from django.conf import settings

from baserow.core.ai_provider.constants import (
    AI_PROVIDER_FEATURE_KUMA,
    AI_PROVIDER_MODEL_CAPABILITY_TEXT,
    AI_PROVIDER_MODEL_CAPABILITY_TOOLS,
)
from baserow.core.ai_provider.handler import AIProviderHandler
from baserow.core.ai_provider.registries import AIProviderModelFeatureType
from baserow.core.ai_provider.resolution import ScopedAIProviderState
from baserow.core.models import Workspace

from .constants import (
    MODEL_SOURCE_DATABASE,
    MODEL_SOURCE_DISABLED,
    MODEL_SOURCE_LEGACY,
    MODEL_SOURCE_UNAVAILABLE,
)


@dataclass(frozen=True)
class AssistantModel:
    """The provider model that serves the assistant of a workspace."""

    provider_type: str
    model_identifier: str
    source: str
    tools_supported: bool = True
    """False when the last test of the model found that it can't call tools."""


def get_legacy_model() -> AssistantModel | None:
    """
    :return: The model of the deprecated ``BASEROW_ASSISTANT_LLM_MODEL``
        environment variable, written as ``provider:model``, or None.
    """

    value = (settings.BASEROW_ASSISTANT_LLM_MODEL or "").strip()
    if not value:
        return None
    # The deprecated variable was also written `provider/model`; a slash before any
    # colon is the separator, the rest of the value is the model identifier.
    slash = value.find("/")
    colon = value.find(":")
    if slash != -1 and (colon == -1 or slash < colon):
        value = value.replace("/", ":", 1)
    provider_type, separator, model_identifier = value.partition(":")
    if not separator or not provider_type or not model_identifier:
        return None
    return AssistantModel(provider_type, model_identifier, MODEL_SOURCE_LEGACY)


class KumaAIProviderModelFeatureType(AIProviderModelFeatureType):
    """The assistant needs a model that writes text and calls tools."""

    type = AI_PROVIDER_FEATURE_KUMA
    supports_default_model = True
    required_model_capabilities = (
        AI_PROVIDER_MODEL_CAPABILITY_TEXT,
        AI_PROVIDER_MODEL_CAPABILITY_TOOLS,
    )

    def resolve_model(
        self,
        workspace: Workspace | None,
        state: ScopedAIProviderState | None = None,
    ) -> tuple[AssistantModel | None, str]:
        """
        :param workspace: The workspace, or None for the instance.
        :param state: The loaded provider state of the scope, if available.
        :return: The model that serves the scope and where it comes from. A
            selected model that can't serve the scope is never replaced by the
            environment's, because someone chose it on purpose.
        """

        setting = next(
            value
            for value in AIProviderHandler.list_feature_settings(workspace, state)
            if value["feature_type"] == self.type
        )
        feature_state = setting["state"]
        if feature_state == "disabled":
            return None, MODEL_SOURCE_DISABLED
        model = setting["model"]
        if model is not None:
            return (
                AssistantModel(
                    model.provider_config.provider_type,
                    model.model_identifier,
                    MODEL_SOURCE_DATABASE,
                    model.last_test_capabilities.get("tools", {}).get("status")
                    != "failure",
                ),
                MODEL_SOURCE_DATABASE,
            )
        if feature_state == "invalid" or setting["inherited_state"] == "invalid":
            return None, MODEL_SOURCE_UNAVAILABLE
        legacy = get_legacy_model()
        if legacy is not None:
            return legacy, MODEL_SOURCE_LEGACY
        return None, MODEL_SOURCE_UNAVAILABLE

    def get_workspace_availability(
        self,
        workspace: Workspace | None,
        state: ScopedAIProviderState | None = None,
    ) -> dict:
        model, source = self.resolve_model(workspace, state)
        return {"is_enabled": model is not None, "state": source}
