from django.apps import AppConfig


class DateDependencyConfig(AppConfig):
    name = "baserow.contrib.date_dependency"
    label = "date_dependency"

    def ready(self):
        from baserow.contrib.database.field_rules.registries import (
            field_rules_type_registry,
        )
        from baserow.core.mcp.registries import mcp_tool_registry

        from .field_rule_types import DateDependencyFieldRuleType
        from .mcp import MCP_TOOL_TYPES

        field_rules_type_registry.register(DateDependencyFieldRuleType())

        for mcp_tool_type in MCP_TOOL_TYPES:
            mcp_tool_registry.register(mcp_tool_type())
