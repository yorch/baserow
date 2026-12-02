"""
Helpers to declare the MCP tools of a feature app in a compact table. Every tool is a
``DomainFunctionMCPTool``, so a bad request reports what to fix, and its kind decides
the group and the annotations.
"""

from baserow.core.mcp.constants import SCOPE_ADMIN
from baserow.core.mcp.groups import (
    GROUP_ADMIN_DELETE,
    GROUP_ADMIN_EDIT,
    GROUP_ADMIN_READ,
    GROUP_DATABASE_DELETE,
    GROUP_DATABASE_EDIT,
    GROUP_DATABASE_READ,
    GROUP_WORKSPACE_MANAGEMENT_DELETE,
    GROUP_WORKSPACE_MANAGEMENT_EDIT,
    GROUP_WORKSPACE_MANAGEMENT_READ,
)
from baserow.core.mcp.registries import DomainFunctionMCPTool

READ = "read"
EDIT = "edit"
DESTRUCTIVE_EDIT = "destructive_edit"
DELETE = "delete"

_GROUPS = {
    "database": {
        READ: GROUP_DATABASE_READ,
        EDIT: GROUP_DATABASE_EDIT,
        DESTRUCTIVE_EDIT: GROUP_DATABASE_EDIT,
        DELETE: GROUP_DATABASE_DELETE,
    },
    "workspace_management": {
        READ: GROUP_WORKSPACE_MANAGEMENT_READ,
        EDIT: GROUP_WORKSPACE_MANAGEMENT_EDIT,
        DESTRUCTIVE_EDIT: GROUP_WORKSPACE_MANAGEMENT_EDIT,
        DELETE: GROUP_WORKSPACE_MANAGEMENT_DELETE,
    },
    "admin": {
        READ: GROUP_ADMIN_READ,
        EDIT: GROUP_ADMIN_EDIT,
        DESTRUCTIVE_EDIT: GROUP_ADMIN_EDIT,
        DELETE: GROUP_ADMIN_DELETE,
    },
}


def build_tool_type(
    area: str,
    kind: str,
    name: str,
    title: str,
    function,
    **attributes,
) -> type[DomainFunctionMCPTool]:
    """
    Builds the class of a tool.

    :param area: ``database``, ``workspace_management`` or ``admin``. The admin area
        makes it a tool of the staff-scoped endpoint.
    :param kind: ``READ``, ``EDIT``, ``DESTRUCTIVE_EDIT`` (changes or overwrites
        existing data) or ``DELETE``.
    :param name: The tool name, which must be unique in the registry.
    :param function: The shared tool function, decorated with ``tool_execution``.
    :param attributes: Extra class attributes, like ``off_by_default``.
    """

    class_name = "".join(part.capitalize() for part in name.split("_")) + "McpTool"
    attrs = {
        "type": name,
        "title": title,
        "function": staticmethod(function),
        "group": _GROUPS[area][kind],
        "read_only": kind == READ,
        "destructive": kind in (DESTRUCTIVE_EDIT, DELETE),
    }
    if area == "admin":
        attrs["scope"] = SCOPE_ADMIN
        attrs["open_world"] = True
    attrs.update(attributes)
    return type(class_name, (DomainFunctionMCPTool,), attrs)
