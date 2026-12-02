from typing import Optional

from django.contrib.auth.models import AbstractUser

from baserow.contrib.database.fields.operations import ListFieldsOperationType
from baserow.contrib.database.rows.operations import UpdateDatabaseRowOperationType
from baserow.contrib.database.table.models import Table
from baserow.contrib.database.views.models import View
from baserow.contrib.database.views.operations import UpdateViewRowOperationType
from baserow.contrib.database.views.utils import check_permissions_with_view_fallback
from baserow.core.handler import CoreHandler


def check_can_generate_ai_values(
    user: AbstractUser, table: Table, view: Optional[View] = None
):
    """
    Generating values spends the credits of an AI provider and overwrites cell values,
    so seeing the fields of the table is not enough: the user must also be allowed to
    update the rows, either of the table or, when the generation runs for a view, of
    that view.

    :param user: The user that starts or runs the generation.
    :param table: The table of the AI field.
    :param view: The view the rows are selected with, if any.
    :raises PermissionDenied: When the user isn't allowed to generate the values.
    """

    workspace = table.database.workspace
    CoreHandler().check_permissions(
        user, ListFieldsOperationType.type, workspace=workspace, context=table
    )
    if view is None:
        CoreHandler().check_permissions(
            user,
            UpdateDatabaseRowOperationType.type,
            workspace=workspace,
            context=table,
        )
    else:
        check_permissions_with_view_fallback(
            UpdateDatabaseRowOperationType.type,
            UpdateViewRowOperationType.type,
            user,
            table,
            view,
        )
