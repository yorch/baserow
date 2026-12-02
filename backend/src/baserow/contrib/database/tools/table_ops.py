"""
Table lifecycle tools shared by the clients that act for a user: rename, trash and
reorder tables, through their undoable actions.
"""

from typing import Annotated, Any

from django.db import transaction
from django.utils.translation import gettext as _

from pydantic import Field

from baserow.contrib.database.table.actions import (
    DeleteTableActionType,
    UpdateTableActionType,
)
from baserow.contrib.database.table.handler import TableHandler
from baserow.contrib.database.table.models import Table
from baserow.core.tools import ToolContext, tool_execution


def get_listed_table(ctx: ToolContext, table_id: int) -> Table:
    """
    Get a table of the context's workspace the user can list.

    :raises Table.DoesNotExist: When it is not listed to the user.
    """

    return (
        TableHandler().list_workspace_tables(ctx.user, ctx.workspace).get(id=table_id)
    )


@tool_execution
def update_table(
    ctx: ToolContext,
    table_id: Annotated[int, Field(description="The ID of the table to rename.")],
    name: Annotated[
        str,
        Field(min_length=1, max_length=255, description="The new name of the table."),
    ],
) -> dict[str, Any]:
    """
    Rename a table. Returns its id, name and database_id, and changed, which is false
    when it already had that name.
    """

    table = get_listed_table(ctx, table_id)
    changed = table.name != name
    if changed:
        ctx.update_status(_("Renaming table %(name)s...") % {"name": table.name})
        with transaction.atomic():
            table = UpdateTableActionType.do(ctx.user, table, name=name)
    return {
        "updated_table": {
            "id": table.id,
            "name": table.name,
            "database_id": table.database_id,
        },
        "changed": changed,
    }


@tool_execution
def delete_table(
    ctx: ToolContext,
    table_id: Annotated[int, Field(description="The ID of the table to delete.")],
) -> dict[str, Any]:
    """
    Move a table with all its rows to the trash. It can be restored with
    restore_from_trash until the trash is emptied.
    """

    table = get_listed_table(ctx, table_id)
    ctx.update_status(_("Deleting table %(name)s...") % {"name": table.name})
    details = {"id": table.id, "name": table.name, "database_id": table.database_id}
    with transaction.atomic():
        DeleteTableActionType.do(ctx.user, table)
    return {"deleted_table": details}
