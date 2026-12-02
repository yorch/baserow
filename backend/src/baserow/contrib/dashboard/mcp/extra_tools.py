"""
MCP tools to delete dashboards.
"""

from baserow.contrib.dashboard.tools import dashboards
from baserow.core.mcp.groups import GROUP_DASHBOARD_DELETE
from baserow.core.mcp.registries import DomainFunctionMCPTool, mcp_tool_registry


class DeleteDashboardMcpTool(DomainFunctionMCPTool):
    type = "delete_dashboard"
    group = GROUP_DASHBOARD_DELETE
    title = "Delete a dashboard"
    destructive = True
    function = dashboards.delete_dashboard


def register_extra_tools() -> None:
    mcp_tool_registry.register(DeleteDashboardMcpTool())
