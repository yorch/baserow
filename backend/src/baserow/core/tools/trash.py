"""
Trash tools shared by the clients that act for a user: see what was deleted in the
workspace and restore it.
"""

from typing import Annotated, Any

from django.conf import settings

from pydantic import Field

from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.errors import ToolInputError
from baserow.core.tools.results import fit_result
from baserow.core.trash.actions import RestoreFromTrashActionType
from baserow.core.trash.handler import TrashHandler

MAX_TRASH_PAGE_SIZE = 50


@tool_execution
def list_trash(
    ctx: ToolContext,
    application_id: Annotated[
        int | None,
        Field(description="Only list the trash of this application, like a database."),
    ] = None,
    page: Annotated[int, Field(ge=1, description="The page to return.")] = 1,
    size: Annotated[
        int,
        Field(ge=1, le=MAX_TRASH_PAGE_SIZE, description="The entries a page."),
    ] = 20,
) -> dict[str, Any]:
    """
    List what was deleted in the workspace and can still be restored, newest first:
    tables, fields, rows, views, applications and more. Restore an entry with
    restore_from_trash, passing its trash_item_type, trash_item_id and, when it has
    one, parent_trash_item_id. A child, like a table, can only be restored after its
    parent, like its database.
    """

    entries = TrashHandler.get_trash_contents(
        ctx.user, ctx.workspace.id, application_id
    )
    total = entries.count()
    offset = (page - 1) * size
    return fit_result(
        {
            "count": total,
            "results": [
                {
                    "trash_item_type": entry.trash_item_type,
                    "trash_item_id": entry.trash_item_id,
                    "parent_trash_item_id": entry.parent_trash_item_id,
                    "name": entry.name,
                    "names": entry.names,
                    "parent_name": entry.parent_name,
                    "application_id": entry.application_id,
                    "trashed_at": entry.trashed_at.isoformat(),
                    "trashed_by": (
                        entry.user_who_trashed.first_name
                        if entry.user_who_trashed
                        else None
                    ),
                }
                for entry in entries[offset : offset + size]
            ],
            "page": page,
            "has_more": offset + size < total,
        },
        settings.BASEROW_MCP_MAX_RESPONSE_CHARS,
    )


@tool_execution
def restore_from_trash(
    ctx: ToolContext,
    trash_item_type: Annotated[
        str, Field(description="The trash_item_type of the entry, from list_trash.")
    ],
    trash_item_id: Annotated[
        int, Field(description="The trash_item_id of the entry, from list_trash.")
    ],
    parent_trash_item_id: Annotated[
        int | None,
        Field(description="The parent_trash_item_id of the entry, when it has one."),
    ] = None,
) -> dict[str, Any]:
    """
    Restore something from the trash exactly as it was, with its data. Restoring
    needs the same permission as deleting it, and a parent must be restored before
    its children.
    """

    entry = TrashHandler.get_trash_entry(
        trash_item_type, trash_item_id, parent_trash_item_id
    )
    if entry.workspace_id != ctx.workspace.id:
        raise ToolInputError("That entry is not in the trash of this workspace.")
    RestoreFromTrashActionType.do(
        ctx.user, trash_item_type, trash_item_id, parent_trash_item_id
    )
    return {
        "restored": {
            "trash_item_type": trash_item_type,
            "trash_item_id": trash_item_id,
            "name": entry.name,
        }
    }
