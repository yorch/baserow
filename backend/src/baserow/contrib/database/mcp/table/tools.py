from typing import Annotated, Any

from pydantic import Field

from baserow.contrib.database.mcp.table.schemas import ListDatabasesInput
from baserow.contrib.database.tools import databases, table_ops, tables
from baserow.core.mcp.groups import (
    GROUP_DATABASE_DELETE,
    GROUP_DATABASE_EDIT,
    GROUP_DATABASE_READ,
)
from baserow.core.mcp.models import MCPEndpoint
from baserow.core.mcp.registries import DomainFunctionMCPTool, FunctionMCPTool, MCPTool
from baserow.core.tools import ToolContext, applications, tool_execution


# FunctionMCPTool only accepts functions that start a tool execution.
@tool_execution
def list_database_applications(
    ctx: ToolContext,
    page: Annotated[int, Field(ge=1, description="The page to return.")] = 1,
    size: Annotated[
        int,
        Field(
            ge=1,
            le=applications.MAX_PAGE_SIZE,
            description="The number of applications a page.",
        ),
    ] = 20,
) -> dict[str, Any]:
    """
    List the databases in the workspace, with their id, name and type, in sidebar
    order. Returns one page, the total count, and whether more pages follow.
    """

    return applications.list_applications(ctx, ["database"], page, size)


class ListApplicationsMcpTool(FunctionMCPTool):
    # Databases only: the tool is in the database read group. Other application
    # types are listed by their own groups' tools.
    type = "list_applications"
    group = GROUP_DATABASE_READ
    title = "List databases"
    read_only = True
    function = list_database_applications


# TODO: remove after 2.6. Kept because existing connections allow it by name.
class ListDatabasesMcpTool(MCPTool):
    """
    List all databases in the workspace.
    Use this to discover database IDs before listing tables.
    """

    type = "list_databases"
    group = GROUP_DATABASE_READ
    title = "List all databases"
    read_only = True
    input_schema = ListDatabasesInput

    def _sync_call(self, endpoint: MCPEndpoint, args: ListDatabasesInput) -> list[dict]:
        ctx = ToolContext(
            user=endpoint.user,
            workspace=endpoint.workspace,
            timezone=endpoint.user.profile.timezone,
        )
        databases = applications.visible_applications(ctx, ["database"])
        return [{"id": db.id, "name": db.name, "order": db.order} for db in databases]


class ListTablesMcpTool(FunctionMCPTool):
    type = "list_tables"
    group = GROUP_DATABASE_READ
    title = "List tables"
    read_only = True
    function = tables.list_tables
    # A legacy default tool, whose clients may still send arguments it dropped.
    ignore_extra_arguments = True


class CreateDatabaseMcpTool(FunctionMCPTool):
    type = "create_database"
    group = GROUP_DATABASE_EDIT
    title = "Create a database"
    read_only = False
    destructive = False
    function = databases.create_database


class UpdateDatabaseMcpTool(FunctionMCPTool):
    type = "update_database"
    group = GROUP_DATABASE_EDIT
    title = "Rename a database"
    read_only = False
    destructive = True
    function = databases.update_database


class CreateTablesMcpTool(FunctionMCPTool):
    type = "create_tables"
    group = GROUP_DATABASE_EDIT
    title = "Create tables"
    read_only = False
    destructive = False
    function = tables.create_tables


class UpdateTableMcpTool(DomainFunctionMCPTool):
    type = "update_table"
    group = GROUP_DATABASE_EDIT
    title = "Rename a table"
    destructive = True
    function = table_ops.update_table


class DeleteTableMcpTool(DomainFunctionMCPTool):
    type = "delete_table"
    group = GROUP_DATABASE_DELETE
    title = "Delete a table"
    destructive = True
    function = table_ops.delete_table


class GetTableSchemaMcpTool(FunctionMCPTool):
    type = "get_table_schema"
    group = GROUP_DATABASE_READ
    title = "Get table schema"
    read_only = True
    function = tables.get_table_schema
    # A legacy default tool, whose clients may still send arguments it dropped.
    ignore_extra_arguments = True
