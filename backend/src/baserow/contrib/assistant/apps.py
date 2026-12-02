from django.apps import AppConfig


class AssistantConfig(AppConfig):
    name = "baserow.contrib.assistant"
    label = "assistant"

    def ready(self):
        from baserow.api.settings.registries import settings_data_registry
        from baserow.core.ai_provider.registries import (
            ai_provider_model_feature_type_registry,
        )
        from baserow.core.chat_runs.registries import chat_run_type_registry
        from baserow.core.registries import operation_type_registry, plugin_registry

        from .ai_provider_feature_types import KumaAIProviderModelFeatureType
        from .chat_run_type import AssistantChatRunType
        from .operations import ChatAssistantChatOperationType
        from .plugins import AssistantPlugin
        from .settings_data import KumaSettingsDataType

        plugin_registry.register(AssistantPlugin())
        operation_type_registry.register(ChatAssistantChatOperationType())
        chat_run_type_registry.register(AssistantChatRunType())
        ai_provider_model_feature_type_registry.register(
            KumaAIProviderModelFeatureType()
        )
        settings_data_registry.register(KumaSettingsDataType())

        from . import tasks  # noqa: F401
