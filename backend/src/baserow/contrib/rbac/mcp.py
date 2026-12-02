from baserow.core.mcp.groups import (
    GROUP_WORKSPACE_MANAGEMENT_DELETE,
    GROUP_WORKSPACE_MANAGEMENT_EDIT,
    GROUP_WORKSPACE_MANAGEMENT_READ,
)
from baserow.core.mcp.registries import FunctionMCPTool

from . import tools


class RbacReadMCPTool(FunctionMCPTool):
    group = GROUP_WORKSPACE_MANAGEMENT_READ
    read_only = True


class RbacEditMCPTool(FunctionMCPTool):
    group = GROUP_WORKSPACE_MANAGEMENT_EDIT


class RbacDestructiveEditMCPTool(FunctionMCPTool):
    group = GROUP_WORKSPACE_MANAGEMENT_EDIT
    destructive = True


class RbacDeleteMCPTool(FunctionMCPTool):
    group = GROUP_WORKSPACE_MANAGEMENT_DELETE
    destructive = True


def _tool(base, name: str, title: str, function, **attributes):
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


MCP_TOOL_TYPES = [
    _tool(RbacReadMCPTool, "list_teams", "List teams", tools.list_teams),
    _tool(RbacReadMCPTool, "get_team", "Get a team", tools.get_team),
    _tool(RbacReadMCPTool, "list_team_members", "List team members", tools.list_team_members),
    _tool(RbacReadMCPTool, "list_roles", "List roles", tools.list_roles),
    _tool(RbacReadMCPTool, "list_role_assignments", "List role assignments", tools.list_role_assignments),
    _tool(RbacReadMCPTool, "list_effective_access", "List who has access", tools.list_effective_access),
    _tool(RbacEditMCPTool, "create_team", "Create a team", tools.create_team),
    _tool(RbacDestructiveEditMCPTool, "update_team", "Update a team", tools.update_team),
    _tool(RbacEditMCPTool, "add_team_member", "Add a team member", tools.add_team_member),
    _tool(RbacEditMCPTool, "invite_to_team", "Invite a person to a team", tools.invite_to_team, open_world=True),
    _tool(RbacEditMCPTool, "create_team_invitation_link", "Create a team invitation link", tools.create_team_invitation_link),
    _tool(RbacDestructiveEditMCPTool, "assign_role", "Give or remove a role", tools.assign_role),
    _tool(RbacEditMCPTool, "invite_with_role_on_object", "Invite a person with a role on one object", tools.invite_with_role_on_object, open_world=True),
    _tool(RbacDeleteMCPTool, "delete_team", "Delete a team", tools.delete_team),
    _tool(RbacDeleteMCPTool, "remove_team_member", "Remove a team member", tools.remove_team_member),
    _tool(RbacDeleteMCPTool, "delete_team_invitation_link", "Delete a team invitation link", tools.delete_team_invitation_link),
]  # fmt: skip
