from typing import Optional

from django.contrib.auth.models import AbstractUser

from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.database.views.models import View

from .exceptions import AIFieldReadOnlyError


def check_can_generate_ai_values(
    user: AbstractUser, ai_field, view: Optional[View] = None, model=None
):
    """
    Checks that the user may generate values for the AI field.

    Generation spends AI provider credits and overwrites cells, so it requires the
    same write access as editing those cells would: the table's update right (or the
    view's fallback right when generating for a view) together with the field's own
    write permissions, as checked by the row handler. A read-only field refuses
    generation.

    :param user: The user that starts or runs the generation.
    :param ai_field: The AI field values are generated for.
    :param view: The view the rows are selected with, if any.
    :param model: The table model, if it has already been generated.
    :raises PermissionDenied: When the user isn't allowed to generate the values.
    :raises AIFieldReadOnlyError: When the field is read-only.
    """

    RowHandler().check_can_update_row_values(
        user,
        ai_field.table,
        [{ai_field.db_column: None}],
        model=model,
        view=view,
    )
    if ai_field.read_only:
        raise AIFieldReadOnlyError()
