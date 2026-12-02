from baserow.core.mcp.factory import (
    DELETE,
    DESTRUCTIVE_EDIT,
    EDIT,
    READ,
    build_tool_type,
)

from . import tools

MCP_TOOL_TYPES = [
    build_tool_type("admin", READ, "admin_list_auth_providers", "List the authentication providers", tools.admin_list_auth_providers),
    build_tool_type("admin", EDIT, "admin_create_auth_provider", "Create an authentication provider", tools.admin_create_auth_provider),
    build_tool_type("admin", DESTRUCTIVE_EDIT, "admin_update_auth_provider", "Update an authentication provider", tools.admin_update_auth_provider),
    build_tool_type("admin", DELETE, "admin_delete_auth_provider", "Delete an authentication provider", tools.admin_delete_auth_provider),
]  # fmt: skip
