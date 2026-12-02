"""
MCP tools to delete application builders, pages and data sources.
"""

from baserow.contrib.builder.tools import applications, data_sources, pages
from baserow.core.mcp.groups import GROUP_BUILDER_DELETE
from baserow.core.mcp.registries import DomainFunctionMCPTool, mcp_tool_registry


class DeleteBuilderMcpTool(DomainFunctionMCPTool):
    type = "delete_builder"
    group = GROUP_BUILDER_DELETE
    title = "Delete an application builder"
    destructive = True
    function = applications.delete_builder


class DeletePageMcpTool(DomainFunctionMCPTool):
    type = "delete_page"
    group = GROUP_BUILDER_DELETE
    title = "Delete a page"
    destructive = True
    function = pages.delete_page


class DeleteDataSourceMcpTool(DomainFunctionMCPTool):
    type = "delete_data_source"
    group = GROUP_BUILDER_DELETE
    title = "Delete a data source"
    destructive = True
    function = data_sources.delete_data_source


EXTRA_TOOLS = [DeleteBuilderMcpTool, DeletePageMcpTool, DeleteDataSourceMcpTool]


def register_extra_tools() -> None:
    for tool_class in EXTRA_TOOLS:
        mcp_tool_registry.register(tool_class())
