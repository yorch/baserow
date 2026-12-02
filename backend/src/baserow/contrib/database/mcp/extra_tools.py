"""
MCP tools that read and shape the data of tables beyond the first set: single rows,
counts and aggregations, row history, moving rows, deleting databases, changing and
copying fields, and updating, sharing and grouping views.
"""

from baserow.contrib.database.tools import (
    databases,
    exports,
    field_ops,
    rows,
    view_more,
)
from baserow.core.mcp.groups import (
    GROUP_DATABASE_DELETE,
    GROUP_DATABASE_EDIT,
    GROUP_DATABASE_READ,
)
from baserow.core.mcp.registries import DomainFunctionMCPTool, mcp_tool_registry


class GetRowMcpTool(DomainFunctionMCPTool):
    type = "get_row"
    group = GROUP_DATABASE_READ
    title = "Get a row"
    read_only = True
    function = rows.get_row


class CountRowsMcpTool(DomainFunctionMCPTool):
    type = "count_rows"
    group = GROUP_DATABASE_READ
    title = "Count rows"
    read_only = True
    function = rows.count_rows


class AggregateRowsMcpTool(DomainFunctionMCPTool):
    type = "aggregate_rows"
    group = GROUP_DATABASE_READ
    title = "Aggregate rows"
    read_only = True
    function = rows.aggregate_rows


class ListRowHistoryMcpTool(DomainFunctionMCPTool):
    type = "list_row_history"
    group = GROUP_DATABASE_READ
    title = "List the history of a row"
    read_only = True
    function = rows.list_row_history


class MoveRowMcpTool(DomainFunctionMCPTool):
    type = "move_row"
    group = GROUP_DATABASE_EDIT
    title = "Move a row"
    destructive = True
    function = rows.move_row


class DeleteDatabaseMcpTool(DomainFunctionMCPTool):
    type = "delete_database"
    group = GROUP_DATABASE_DELETE
    title = "Delete a database"
    destructive = True
    function = databases.delete_database


class ChangePrimaryFieldMcpTool(DomainFunctionMCPTool):
    type = "change_primary_field"
    group = GROUP_DATABASE_EDIT
    title = "Change the primary field"
    destructive = True
    function = field_ops.change_primary_field


class DuplicateFieldMcpTool(DomainFunctionMCPTool):
    type = "duplicate_field"
    group = GROUP_DATABASE_EDIT
    title = "Duplicate a field"
    function = field_ops.duplicate_field


class UpdateViewMcpTool(DomainFunctionMCPTool):
    type = "update_view"
    group = GROUP_DATABASE_EDIT
    title = "Update a view"
    destructive = True
    # Sharing a view makes its rows reachable with a link.
    open_world = True
    function = view_more.update_view


class DuplicateViewMcpTool(DomainFunctionMCPTool):
    type = "duplicate_view"
    group = GROUP_DATABASE_EDIT
    title = "Duplicate a view"
    function = view_more.duplicate_view


class AddViewFilterMcpTool(DomainFunctionMCPTool):
    type = "add_view_filter"
    group = GROUP_DATABASE_EDIT
    title = "Add a view filter"
    function = view_more.add_view_filter


class UpdateViewFilterMcpTool(DomainFunctionMCPTool):
    type = "update_view_filter"
    group = GROUP_DATABASE_EDIT
    title = "Update a view filter"
    destructive = True
    function = view_more.update_view_filter


class CreateViewFilterGroupMcpTool(DomainFunctionMCPTool):
    type = "create_view_filter_group"
    group = GROUP_DATABASE_EDIT
    title = "Create a view filter group"
    function = view_more.create_view_filter_group


class UpdateViewFilterGroupMcpTool(DomainFunctionMCPTool):
    type = "update_view_filter_group"
    group = GROUP_DATABASE_EDIT
    title = "Update a view filter group"
    destructive = True
    function = view_more.update_view_filter_group


class DeleteViewFilterGroupMcpTool(DomainFunctionMCPTool):
    type = "delete_view_filter_group"
    group = GROUP_DATABASE_DELETE
    title = "Delete a view filter group"
    destructive = True
    function = view_more.delete_view_filter_group


class SetViewGroupBysMcpTool(DomainFunctionMCPTool):
    type = "set_view_group_bys"
    group = GROUP_DATABASE_EDIT
    title = "Group the rows of a view"
    destructive = True
    function = view_more.set_view_group_bys


class UpdateViewFieldOptionsMcpTool(DomainFunctionMCPTool):
    type = "update_view_field_options"
    group = GROUP_DATABASE_EDIT
    title = "Update the field options of a view"
    destructive = True
    function = view_more.update_view_field_options


class ListExportTypesMcpTool(DomainFunctionMCPTool):
    type = "list_export_types"
    group = GROUP_DATABASE_READ
    title = "List the export file types"
    read_only = True
    function = exports.list_export_types


class ExportTableMcpTool(DomainFunctionMCPTool):
    type = "export_table"
    group = GROUP_DATABASE_EDIT
    title = "Export a table or view to a file"
    function = exports.export_table


class GetTableExportMcpTool(DomainFunctionMCPTool):
    type = "get_table_export"
    group = GROUP_DATABASE_READ
    title = "Get the progress of a table export"
    read_only = True
    function = exports.get_table_export


EXTRA_TOOLS = [
    GetRowMcpTool,
    CountRowsMcpTool,
    AggregateRowsMcpTool,
    ListRowHistoryMcpTool,
    MoveRowMcpTool,
    DeleteDatabaseMcpTool,
    ChangePrimaryFieldMcpTool,
    DuplicateFieldMcpTool,
    UpdateViewMcpTool,
    DuplicateViewMcpTool,
    AddViewFilterMcpTool,
    UpdateViewFilterMcpTool,
    CreateViewFilterGroupMcpTool,
    UpdateViewFilterGroupMcpTool,
    DeleteViewFilterGroupMcpTool,
    SetViewGroupBysMcpTool,
    UpdateViewFieldOptionsMcpTool,
    ListExportTypesMcpTool,
    ExportTableMcpTool,
    GetTableExportMcpTool,
]


def register_extra_tools() -> None:
    for tool_class in EXTRA_TOOLS:
        mcp_tool_registry.register(tool_class())
