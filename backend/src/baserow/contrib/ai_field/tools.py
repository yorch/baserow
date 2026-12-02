"""
AI field tools, shared by the MCP server. They start the same background jobs as the
AI field endpoints, with the same permission checks.
"""

from typing import Annotated, Any

from django.conf import settings
from django.db import transaction

from pydantic import Field

from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.fields.models import Field as BaserowField
from baserow.contrib.database.table.handler import TableHandler
from baserow.core.jobs.handler import JobHandler
from baserow.core.jobs.registries import job_type_registry
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.errors import ToolInputError
from baserow.core.tools.management import plain

from .constants import GENERATE_AI_VALUES_JOB_TYPE
from .models import AIField


@tool_execution
def generate_ai_field_values(
    ctx: ToolContext,
    field_id: Annotated[int, Field(ge=1, description="The id of the AI field.")],
    row_ids: Annotated[
        list[Annotated[int, Field(ge=1)]] | None,
        Field(
            max_length=settings.BATCH_ROWS_SIZE_LIMIT,
            description="Only these rows get a new value. The rows of the view, or "
            "all the rows, when omitted.",
        ),
    ] = None,
    view_id: Annotated[
        int | None,
        Field(ge=1, description="Only the rows the view shows get a new value."),
    ] = None,
    only_empty: Annotated[
        bool, Field(description="Whether only the empty cells get a new value.")
    ] = False,
) -> dict[str, Any]:
    """
    Generate the values of an AI field with the AI model of the field, for some rows,
    the rows of a view or all the rows. This overwrites the current values and uses
    the AI provider of the workspace. It runs in the background: read the progress
    with get_job.
    """

    from baserow.api.jobs.serializers import JobSerializer

    if row_ids is not None and view_id is not None:
        raise ToolInputError("Give row_ids or view_id, not both.")
    if row_ids is not None and not row_ids:
        raise ToolInputError("row_ids must hold at least one row.")
    tables = TableHandler().list_workspace_tables(ctx.user, ctx.workspace)
    field = FieldHandler().get_field(
        field_id, base_queryset=BaserowField.objects.filter(table__in=tables)
    )
    if not isinstance(field.specific, AIField):
        raise ToolInputError("The field is not an AI field.")
    values: dict[str, Any] = {"field_id": field_id, "only_empty": only_empty}
    if row_ids is not None:
        values["row_ids"] = row_ids
    if view_id is not None:
        values["view_id"] = view_id
    with transaction.atomic():
        job = JobHandler().create_and_start_job(
            ctx.user, GENERATE_AI_VALUES_JOB_TYPE, **values
        )
    return plain(job_type_registry.get_serializer(job, JobSerializer).data)
