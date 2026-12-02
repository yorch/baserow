"""
Field lifecycle tools shared by the clients that act for a user: change the primary
field and duplicate a field, through their undoable actions.
"""

from typing import Annotated, Any

from django.db import transaction
from django.utils.translation import gettext as _

from pydantic import Field

from baserow.contrib.database.fields.actions import (
    ChangePrimaryFieldActionType,
    DuplicateFieldActionType,
)
from baserow.contrib.database.fields.registries import field_type_registry
from baserow.contrib.database.tools.fields import FieldItem, _get_field
from baserow.core.tools import ToolContext, tool_execution


@tool_execution
def change_primary_field(
    ctx: ToolContext,
    field_id: Annotated[
        int,
        Field(
            description="The ID of the field that becomes the primary field of its "
            "table, from get_table_schema."
        ),
    ],
) -> dict[str, Any]:
    """
    Make another field the primary field of its table. The old primary field
    becomes a regular field. Not every field type can be primary: a link_row, file
    or multiple_select field can't be, for example.
    """

    field = _get_field(ctx, field_id).specific
    ctx.update_status(
        _("Changing the primary field to %(name)s...") % {"name": field.name}
    )
    with transaction.atomic():
        new_primary, old_primary = ChangePrimaryFieldActionType.do(
            ctx.user, field.table, field
        )
    return {
        "primary_field": FieldItem.from_django_orm(new_primary).model_dump(),
        "previous_primary_field": FieldItem.from_django_orm(old_primary).model_dump(),
    }


@tool_execution
def duplicate_field(
    ctx: ToolContext,
    field_id: Annotated[
        int, Field(description="The ID of the field to copy, from get_table_schema.")
    ],
    with_data: Annotated[
        bool, Field(description="Also copy the values of every row.")
    ] = False,
) -> dict[str, Any]:
    """
    Copy a field in its table, as a new field named like the original with a number
    appended. Pass with_data to copy the values too. The primary field and fields
    that depend on other fields cannot always be copied with their data.
    """

    field = _get_field(ctx, field_id).specific
    ctx.update_status(_("Duplicating field %(name)s...") % {"name": field.name})
    with transaction.atomic():
        new_field, updated_fields = DuplicateFieldActionType.do(
            ctx.user, field, duplicate_data=with_data
        )
    return {
        "duplicated_field": FieldItem.from_django_orm(new_field).model_dump(),
        "type": field_type_registry.get_by_model(new_field.specific_class).type,
    }
