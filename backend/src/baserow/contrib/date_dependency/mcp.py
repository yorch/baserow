from baserow.core.mcp.factory import (
    DELETE,
    DESTRUCTIVE_EDIT,
    EDIT,
    READ,
    build_tool_type,
)

from . import tools

MCP_TOOL_TYPES = [
    build_tool_type("database", READ, "get_date_dependency", "Get the date dependency of a table", tools.get_date_dependency),
    build_tool_type("database", EDIT, "create_date_dependency", "Create a date dependency", tools.create_date_dependency),
    build_tool_type("database", DESTRUCTIVE_EDIT, "update_date_dependency", "Update a date dependency", tools.update_date_dependency),
    build_tool_type("database", DELETE, "delete_date_dependency", "Delete a date dependency", tools.delete_date_dependency),
]  # fmt: skip
