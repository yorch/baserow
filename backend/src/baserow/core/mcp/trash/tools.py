"""
MCP tools to list the trash of the workspace and restore from it.
"""

from baserow.core.mcp.groups import GROUP_TRASH_EDIT, GROUP_TRASH_READ
from baserow.core.mcp.registries import DomainFunctionMCPTool
from baserow.core.tools import trash


class ListTrashMcpTool(DomainFunctionMCPTool):
    type = "list_trash"
    group = GROUP_TRASH_READ
    title = "List the trash"
    read_only = True
    function = trash.list_trash


class RestoreFromTrashMcpTool(DomainFunctionMCPTool):
    type = "restore_from_trash"
    group = GROUP_TRASH_EDIT
    title = "Restore from the trash"
    function = trash.restore_from_trash
