"""
MCP tools to manage the workspace of an endpoint: the workspace itself, members and
invitations, applications, snapshots, webhooks, API tokens, integrations,
notifications and jobs. Together with the staff-scoped admin tools they are
registered by ``register_management_tools``.
"""

from baserow.core.mcp.groups import (
    GROUP_WORKSPACE_MANAGEMENT_DELETE,
    GROUP_WORKSPACE_MANAGEMENT_EDIT,
    GROUP_WORKSPACE_MANAGEMENT_READ,
    AdminDeleteMCPToolGroup,
    AdminEditMCPToolGroup,
    AdminReadMCPToolGroup,
    WorkspaceManagementDeleteMCPToolGroup,
    WorkspaceManagementEditMCPToolGroup,
    WorkspaceManagementReadMCPToolGroup,
    mcp_tool_group_registry,
)
from baserow.core.mcp.registries import FunctionMCPTool, mcp_tool_registry
from baserow.core.tools import workspace_management as wm


class ManagementReadMCPTool(FunctionMCPTool):
    group = GROUP_WORKSPACE_MANAGEMENT_READ
    read_only = True


class ManagementEditMCPTool(FunctionMCPTool):
    group = GROUP_WORKSPACE_MANAGEMENT_EDIT


class ManagementDestructiveEditMCPTool(FunctionMCPTool):
    group = GROUP_WORKSPACE_MANAGEMENT_EDIT
    destructive = True


class ManagementDeleteMCPTool(FunctionMCPTool):
    group = GROUP_WORKSPACE_MANAGEMENT_DELETE
    destructive = True


def _tool(base, name: str, title: str, function, **attributes):
    """Builds a tool class, so the simple ones need no class body."""

    class_name = "".join(part.capitalize() for part in name.split("_")) + "McpTool"
    return type(
        class_name,
        (base,),
        {
            "type": name,
            "title": title,
            "function": staticmethod(function),
            **attributes,
        },
    )


def get_management_tool_classes():
    """The workspace management tools, built lazily so imports stay cheap."""

    from baserow.contrib.database.tools import tokens, webhooks

    return [
        _tool(ManagementReadMCPTool, "list_workspaces", "List the workspace", wm.list_workspaces),
        _tool(ManagementReadMCPTool, "list_workspace_members", "List workspace members", wm.list_workspace_members),
        _tool(ManagementReadMCPTool, "list_workspace_invitations", "List workspace invitations", wm.list_workspace_invitations),
        _tool(ManagementReadMCPTool, "list_snapshots", "List snapshots", wm.list_snapshots),
        _tool(ManagementReadMCPTool, "list_webhooks", "List webhooks", webhooks.list_webhooks),
        _tool(ManagementReadMCPTool, "list_api_tokens", "List API tokens", tokens.list_api_tokens),
        _tool(ManagementReadMCPTool, "list_integrations", "List integrations", wm.list_integrations),
        _tool(ManagementReadMCPTool, "list_notifications", "List notifications", wm.list_notifications),
        _tool(ManagementReadMCPTool, "get_job", "Get the status of a job", wm.get_job),
        _tool(ManagementEditMCPTool, "create_workspace", "Create a workspace", wm.create_workspace, open_world=True),
        _tool(ManagementDestructiveEditMCPTool, "update_workspace", "Rename the workspace", wm.update_workspace),
        _tool(ManagementDestructiveEditMCPTool, "update_workspace_member", "Change a member's role", wm.update_workspace_member),
        _tool(ManagementEditMCPTool, "create_workspace_invitation", "Invite a person", wm.create_workspace_invitation, open_world=True),
        _tool(ManagementDestructiveEditMCPTool, "update_workspace_invitation", "Change an invitation's role", wm.update_workspace_invitation),
        _tool(ManagementEditMCPTool, "duplicate_workspace_application", "Duplicate an application", wm.duplicate_workspace_application),
        _tool(ManagementEditMCPTool, "export_workspace_applications", "Export applications", wm.export_workspace_applications),
        _tool(ManagementEditMCPTool, "create_snapshot", "Create a snapshot", wm.create_snapshot),
        _tool(ManagementEditMCPTool, "restore_snapshot", "Restore a snapshot", wm.restore_snapshot),
        _tool(ManagementEditMCPTool, "create_webhook", "Create a webhook", webhooks.create_webhook, open_world=True),
        _tool(ManagementDestructiveEditMCPTool, "update_webhook", "Update a webhook", webhooks.update_webhook, open_world=True),
        _tool(ManagementEditMCPTool, "create_api_token", "Create an API token", tokens.create_api_token),
        _tool(ManagementDestructiveEditMCPTool, "update_api_token", "Update an API token", tokens.update_api_token),
        _tool(ManagementEditMCPTool, "create_integration", "Create an integration", wm.create_integration),
        _tool(ManagementDestructiveEditMCPTool, "update_integration", "Rename an integration", wm.update_integration),
        _tool(ManagementEditMCPTool, "mark_notifications_read", "Mark notifications as read", wm.mark_notifications_read),
        _tool(ManagementDeleteMCPTool, "delete_workspace", "Delete the workspace", wm.delete_workspace),
        _tool(ManagementDeleteMCPTool, "leave_workspace", "Leave the workspace", wm.leave_workspace),
        _tool(ManagementDeleteMCPTool, "remove_workspace_member", "Remove a member", wm.remove_workspace_member),
        _tool(ManagementDeleteMCPTool, "delete_workspace_invitation", "Delete an invitation", wm.delete_workspace_invitation),
        _tool(ManagementDeleteMCPTool, "delete_workspace_application", "Delete an application", wm.delete_workspace_application),
        _tool(ManagementDeleteMCPTool, "delete_snapshot", "Delete a snapshot", wm.delete_snapshot),
        _tool(ManagementDeleteMCPTool, "delete_webhook", "Delete a webhook", webhooks.delete_webhook),
        _tool(ManagementDeleteMCPTool, "delete_api_token", "Delete an API token", tokens.delete_api_token),
        _tool(ManagementDeleteMCPTool, "delete_integration", "Delete an integration", wm.delete_integration),
    ]  # fmt: skip


def register_management_tools() -> None:
    """Registers the management and admin groups and tools. Called by the core app."""

    from baserow.core.mcp.admin.tools import ADMIN_TOOLS

    for group in (
        WorkspaceManagementReadMCPToolGroup(),
        WorkspaceManagementEditMCPToolGroup(),
        WorkspaceManagementDeleteMCPToolGroup(),
        AdminReadMCPToolGroup(),
        AdminEditMCPToolGroup(),
        AdminDeleteMCPToolGroup(),
    ):
        mcp_tool_group_registry.register(group)
    for tool_class in [*get_management_tool_classes(), *ADMIN_TOOLS]:
        mcp_tool_registry.register(tool_class())
