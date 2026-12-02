from django.apps import AppConfig


class SemanticSearchConfig(AppConfig):
    name = "baserow.contrib.semantic_search"
    label = "semantic_search"

    def ready(self):
        from baserow.api.settings.registries import settings_data_registry
        from baserow.contrib.agent.action_tools.registries import (
            agent_action_type_registry,
        )
        from baserow.contrib.automation.nodes.registries import (
            automation_node_type_registry,
        )
        from baserow.contrib.database.fields.registries import field_extension_registry
        from baserow.contrib.database.search.registries import (
            search_data_updater_registry,
        )
        from baserow.core.mcp.registries import mcp_tool_registry
        from baserow.core.services.registries import service_type_registry

        from .agent_action_types import LocalBaserowSemanticSearchAgentActionType
        from .field_extension import SemanticSearchFieldExtensionType
        from .field_types import (
            AISemanticSearchFieldType,
            EmailSemanticSearchFieldType,
            FormulaSemanticSearchFieldType,
            LongTextSemanticSearchFieldType,
            LookupSemanticSearchFieldType,
            PhoneNumberSemanticSearchFieldType,
            RollupSemanticSearchFieldType,
            TextSemanticSearchFieldType,
            URLSemanticSearchFieldType,
        )
        from .mcp import MCP_TOOL_TYPES
        from .node_types import LocalBaserowSemanticSearchActionNodeType
        from .registries import semantic_search_field_type_registry
        from .service_types import LocalBaserowSemanticSearchServiceType
        from .settings_data import SemanticSearchSettingsDataType
        from .updater import SemanticSearchDataUpdaterType

        for field_type in (
            TextSemanticSearchFieldType,
            LongTextSemanticSearchFieldType,
            URLSemanticSearchFieldType,
            EmailSemanticSearchFieldType,
            PhoneNumberSemanticSearchFieldType,
            FormulaSemanticSearchFieldType,
            LookupSemanticSearchFieldType,
            RollupSemanticSearchFieldType,
            AISemanticSearchFieldType,
        ):
            semantic_search_field_type_registry.register(field_type())

        field_extension_registry.register(SemanticSearchFieldExtensionType())
        search_data_updater_registry.register(SemanticSearchDataUpdaterType())
        settings_data_registry.register(SemanticSearchSettingsDataType())
        service_type_registry.register(LocalBaserowSemanticSearchServiceType())
        automation_node_type_registry.register(
            LocalBaserowSemanticSearchActionNodeType()
        )
        agent_action_type_registry.register(LocalBaserowSemanticSearchAgentActionType())

        for mcp_tool_type in MCP_TOOL_TYPES:
            mcp_tool_registry.register(mcp_tool_type())

        # Imported for its side effect: connecting the signal receivers.
        from . import receivers  # noqa: F401
