"""
The tools of the staff-scoped MCP endpoint. They are only ever offered to, and
callable by, an endpoint without a workspace whose user is staff, see
``MCPTool.scope``.
"""

from baserow.core.mcp.constants import SCOPE_ADMIN
from baserow.core.mcp.groups import (
    GROUP_ADMIN_DELETE,
    GROUP_ADMIN_EDIT,
    GROUP_ADMIN_READ,
)
from baserow.core.mcp.registries import FunctionMCPTool
from baserow.core.tools import admin


class AdminMCPTool(FunctionMCPTool):
    """Base of the admin tools: staff scope, and a fixed group per kind."""

    scope = SCOPE_ADMIN
    # The tools reach people and data outside any one workspace.
    open_world = True


class AdminReadMCPTool(AdminMCPTool):
    group = GROUP_ADMIN_READ
    read_only = True


class AdminEditMCPTool(AdminMCPTool):
    group = GROUP_ADMIN_EDIT


class AdminDestructiveEditMCPTool(AdminMCPTool):
    group = GROUP_ADMIN_EDIT
    destructive = True


class AdminDeleteMCPTool(AdminMCPTool):
    group = GROUP_ADMIN_DELETE
    destructive = True


class AdminListUsersMcpTool(AdminReadMCPTool):
    type = "admin_list_users"
    title = "List users"
    function = admin.admin_list_users


class AdminGetUserMcpTool(AdminReadMCPTool):
    type = "admin_get_user"
    title = "Get a user"
    function = admin.admin_get_user


class AdminDashboardStatsMcpTool(AdminReadMCPTool):
    type = "admin_get_dashboard_stats"
    title = "Get instance statistics"
    function = admin.admin_get_dashboard_stats


class AdminListWorkspacesMcpTool(AdminReadMCPTool):
    type = "admin_list_workspaces"
    title = "List all workspaces"
    function = admin.admin_list_workspaces


class AdminGetInstanceSettingsMcpTool(AdminReadMCPTool):
    type = "admin_get_instance_settings"
    title = "Get instance settings"
    function = admin.admin_get_instance_settings


class AdminListAIProvidersMcpTool(AdminReadMCPTool):
    type = "admin_list_ai_providers"
    title = "List AI providers"
    function = admin.admin_list_ai_providers


class AdminListUserTemplatesMcpTool(AdminReadMCPTool):
    type = "admin_list_user_templates"
    title = "List user templates for review"
    function = admin.admin_list_user_templates


class AdminUserTemplateCountsMcpTool(AdminReadMCPTool):
    type = "admin_get_user_template_counts"
    title = "Count user templates per state"
    function = admin.admin_get_user_template_counts


class AdminUpdateUserMcpTool(AdminDestructiveEditMCPTool):
    # Can lock a user out or grant instance admin rights.
    type = "admin_update_user"
    title = "Edit a user"
    function = admin.admin_update_user


class AdminDisableTwoFactorMcpTool(AdminDestructiveEditMCPTool):
    type = "admin_disable_user_two_factor_auth"
    title = "Disable the two-factor authentication of a user"
    function = admin.admin_disable_user_two_factor_auth


class AdminUpdateInstanceSettingsMcpTool(AdminDestructiveEditMCPTool):
    type = "admin_update_instance_settings"
    title = "Update instance settings"
    function = admin.admin_update_instance_settings


class AdminSetAIProviderActiveMcpTool(AdminEditMCPTool):
    type = "admin_set_ai_provider_active"
    title = "Turn an AI provider on or off"
    function = admin.admin_set_ai_provider_active


class AdminApproveUserTemplateMcpTool(AdminEditMCPTool):
    type = "admin_approve_user_template"
    title = "Approve a user template"
    function = admin.admin_approve_user_template


class AdminRejectUserTemplateMcpTool(AdminDestructiveEditMCPTool):
    type = "admin_reject_user_template"
    title = "Reject a user template"
    function = admin.admin_reject_user_template


class AdminBlockUserTemplateMcpTool(AdminDestructiveEditMCPTool):
    type = "admin_block_user_template"
    title = "Block a user template"
    function = admin.admin_block_user_template


class AdminUnblockUserTemplateMcpTool(AdminEditMCPTool):
    type = "admin_unblock_user_template"
    title = "Unblock a user template"
    function = admin.admin_unblock_user_template


class AdminDeleteUserMcpTool(AdminDeleteMCPTool):
    type = "admin_delete_user"
    title = "Delete a user"
    function = admin.admin_delete_user


class AdminDeleteWorkspaceMcpTool(AdminDeleteMCPTool):
    type = "admin_delete_workspace"
    title = "Delete a workspace"
    function = admin.admin_delete_workspace


ADMIN_TOOLS = [
    AdminListUsersMcpTool,
    AdminGetUserMcpTool,
    AdminDashboardStatsMcpTool,
    AdminListWorkspacesMcpTool,
    AdminGetInstanceSettingsMcpTool,
    AdminListAIProvidersMcpTool,
    AdminListUserTemplatesMcpTool,
    AdminUserTemplateCountsMcpTool,
    AdminUpdateUserMcpTool,
    AdminDisableTwoFactorMcpTool,
    AdminUpdateInstanceSettingsMcpTool,
    AdminSetAIProviderActiveMcpTool,
    AdminApproveUserTemplateMcpTool,
    AdminRejectUserTemplateMcpTool,
    AdminBlockUserTemplateMcpTool,
    AdminUnblockUserTemplateMcpTool,
    AdminDeleteUserMcpTool,
    AdminDeleteWorkspaceMcpTool,
]
