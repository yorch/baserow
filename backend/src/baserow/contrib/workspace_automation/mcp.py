from baserow.core.mcp.factory import (
    DELETE,
    DESTRUCTIVE_EDIT,
    EDIT,
    READ,
    build_tool_type,
)

from . import tools

_workspace = "workspace_management"

MCP_TOOL_TYPES = [
    build_tool_type(_workspace, READ, "get_automatic_snapshot_schedule", "Get an automatic snapshot schedule", tools.get_automatic_snapshot_schedule),
    build_tool_type(_workspace, EDIT, "create_automatic_snapshot_schedule", "Create an automatic snapshot schedule", tools.create_automatic_snapshot_schedule),
    build_tool_type(_workspace, DESTRUCTIVE_EDIT, "update_automatic_snapshot_schedule", "Update an automatic snapshot schedule", tools.update_automatic_snapshot_schedule),
    build_tool_type(_workspace, DELETE, "delete_automatic_snapshot_schedule", "Delete an automatic snapshot schedule", tools.delete_automatic_snapshot_schedule),
    build_tool_type("admin", READ, "admin_list_data_scans", "List data scans", tools.admin_list_data_scans),
    build_tool_type("admin", READ, "admin_list_data_scan_results", "List data scan results", tools.admin_list_data_scan_results),
    build_tool_type("admin", EDIT, "admin_create_data_scan", "Create a data scan", tools.admin_create_data_scan),
    build_tool_type("admin", DESTRUCTIVE_EDIT, "admin_update_data_scan", "Update a data scan", tools.admin_update_data_scan),
    build_tool_type("admin", EDIT, "admin_run_data_scan", "Run a data scan", tools.admin_run_data_scan),
    build_tool_type("admin", DESTRUCTIVE_EDIT, "admin_resolve_data_scan_result", "Resolve a data scan result", tools.admin_resolve_data_scan_result),
    build_tool_type("admin", DELETE, "admin_delete_data_scan", "Delete a data scan", tools.admin_delete_data_scan),
]  # fmt: skip
