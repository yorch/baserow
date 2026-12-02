from django.apps import AppConfig


class AIFieldConfig(AppConfig):
    name = "baserow.contrib.ai_field"
    label = "ai_field"

    def ready(self):
        from baserow.contrib.database.fields.registries import (
            field_converter_registry,
            field_type_registry,
        )
        from baserow.core.action.registries import action_type_registry
        from baserow.core.ai_provider.registries import (
            ai_provider_model_feature_type_registry,
        )
        from baserow.core.jobs.registries import job_type_registry
        from baserow.core.mcp.registries import mcp_tool_registry
        from baserow.core.registries import plugin_registry

        from .actions import GenerateFormulaWithAIActionType
        from .ai_provider_feature_types import AIFieldsAIProviderModelFeatureType
        from .field_types import AIFieldConverter, AIFieldType
        from .job_types import GenerateAIValuesJobType
        from .mcp import MCP_TOOL_TYPES
        from .plugins import AIFieldPlugin
        from .registries import (
            ChoiceAIFieldOutputType,
            TextAIFieldOutputType,
            ai_field_output_registry,
        )

        ai_field_output_registry.register(TextAIFieldOutputType())
        ai_field_output_registry.register(ChoiceAIFieldOutputType())

        field_type_registry.register(AIFieldType())
        field_converter_registry.register(AIFieldConverter())

        job_type_registry.register(GenerateAIValuesJobType())
        action_type_registry.register(GenerateFormulaWithAIActionType())
        ai_provider_model_feature_type_registry.register(
            AIFieldsAIProviderModelFeatureType()
        )
        plugin_registry.register(AIFieldPlugin())

        for mcp_tool_type in MCP_TOOL_TYPES:
            mcp_tool_registry.register(mcp_tool_type())

        from . import (
            receivers,  # noqa: F401
            tasks,  # noqa: F401
        )
