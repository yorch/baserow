from baserow.core.mcp.groups import (
    GROUP_DATABASE_DELETE,
    GROUP_DATABASE_EDIT,
    GROUP_DATABASE_READ,
)
from baserow.core.mcp.registries import DomainFunctionMCPTool, FunctionMCPTool

from . import tools


class ListRowCommentsMcpTool(FunctionMCPTool):
    type = "list_row_comments"
    group = GROUP_DATABASE_READ
    title = "List row comments"
    read_only = True
    function = tools.list_row_comments


class SearchRowCommentsMcpTool(FunctionMCPTool):
    type = "search_row_comments"
    group = GROUP_DATABASE_READ
    title = "Search row comments"
    read_only = True
    function = tools.search_row_comments


class CreateRowCommentsMcpTool(FunctionMCPTool):
    type = "create_row_comments"
    group = GROUP_DATABASE_EDIT
    title = "Create row comments"
    function = tools.create_row_comments


class UpdateRowCommentMcpTool(DomainFunctionMCPTool):
    type = "update_row_comment"
    group = GROUP_DATABASE_EDIT
    title = "Update a row comment"
    destructive = True
    function = tools.update_row_comment


class DeleteRowCommentMcpTool(DomainFunctionMCPTool):
    type = "delete_row_comment"
    group = GROUP_DATABASE_DELETE
    title = "Delete a row comment"
    destructive = True
    function = tools.delete_row_comment
