from baserow.core.mcp.constants import SCOPE_ADMIN
from baserow.core.mcp.groups import (
    GROUP_ADMIN_EDIT,
    GROUP_ADMIN_READ,
    GROUP_AUDIT_LOG_READ,
    GROUP_DATABASE_EDIT,
    GROUP_DATABASE_READ,
    AuditLogReadMCPToolGroup,
    mcp_tool_group_registry,
)
from baserow.core.mcp.registries import (
    DomainFunctionMCPTool,
    FunctionMCPTool,
    mcp_tool_registry,
)

from . import tools


class ListAuditLogMcpTool(FunctionMCPTool):
    type = "list_audit_log"
    group = GROUP_AUDIT_LOG_READ
    title = "List the audit log"
    read_only = True
    # The log shows what everybody did, so it needs a deliberate choice.
    off_by_default = True
    function = tools.list_audit_log


class GetFieldPermissionsMcpTool(DomainFunctionMCPTool):
    type = "get_field_permissions"
    group = GROUP_DATABASE_READ
    title = "Get the permissions of a field"
    read_only = True
    function = tools.get_field_permissions


class UpdateFieldPermissionsMcpTool(DomainFunctionMCPTool):
    type = "update_field_permissions"
    group = GROUP_DATABASE_EDIT
    title = "Change the permissions of a field"
    function = tools.update_field_permissions


class _AdminTool(FunctionMCPTool):
    scope = SCOPE_ADMIN
    open_world = True


class AdminListAuditLogMcpTool(_AdminTool):
    type = "admin_list_audit_log"
    group = GROUP_ADMIN_READ
    title = "List the audit log of the instance"
    read_only = True
    function = tools.admin_list_audit_log


class AdminGetAuditLogExportMcpTool(_AdminTool):
    type = "admin_get_audit_log_export"
    group = GROUP_ADMIN_READ
    title = "Get an audit log export"
    read_only = True
    function = tools.admin_get_audit_log_export


class AdminExportAuditLogMcpTool(_AdminTool):
    type = "admin_export_audit_log"
    group = GROUP_ADMIN_EDIT
    title = "Export the audit log to CSV"
    function = tools.admin_export_audit_log


def register_mcp_tools() -> None:
    """Registers the group and the tools of this app. Called when the app is ready."""

    mcp_tool_group_registry.register(AuditLogReadMCPToolGroup())
    for tool in (
        ListAuditLogMcpTool(),
        GetFieldPermissionsMcpTool(),
        UpdateFieldPermissionsMcpTool(),
        AdminListAuditLogMcpTool(),
        AdminGetAuditLogExportMcpTool(),
        AdminExportAuditLogMcpTool(),
    ):
        mcp_tool_registry.register(tool)
