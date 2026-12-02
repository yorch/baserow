"""
Table export tools shared by the clients that act for a user. They start the same
export jobs as the export endpoint, with every exporter type registered on the
instance (CSV, and the JSON, XML, Excel and files types of the export_types app).
"""

from typing import Annotated, Any

from django.db import transaction

from pydantic import Field

from baserow.contrib.database.api.export.serializers import ExportJobSerializer
from baserow.contrib.database.api.export.views import _validate_options
from baserow.contrib.database.export.handler import ExportHandler
from baserow.contrib.database.export.models import ExportJob
from baserow.contrib.database.export.operations import ExportTableOperationType
from baserow.contrib.database.export.registries import table_exporter_registry
from baserow.contrib.database.tools.tables import get_table
from baserow.contrib.database.tools.views import get_view
from baserow.core.jobs.exceptions import JobDoesNotExist
from baserow.core.jobs.handler import JobHandler
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.errors import ToolInputError
from baserow.core.tools.management import plain


def _serialize_export(job: ExportJob) -> dict[str, Any]:
    return plain(ExportJobSerializer(job).data)


@tool_execution
def list_export_types(ctx: ToolContext) -> list[dict[str, Any]]:
    """
    List the file types a table can be exported to, with the options each one
    accepts besides the common ones of export_table.
    """

    common = {
        "view_id",
        "exporter_type",
        "export_charset",
        "filters",
        "order_by",
        "group_by",
        "fields",
        "include_row_id",
        "include_primary_field",
    }
    option_serializers = table_exporter_registry.get_option_serializer_map()
    types = []
    for exporter_type in table_exporter_registry.get_all():
        serializer = option_serializers[exporter_type.type]()
        options = {
            name: {
                "type": type(field).__name__.replace("Field", "").lower(),
                "help": str(field.help_text or ""),
            }
            for name, field in serializer.fields.items()
            if name not in common
        }
        types.append(
            {
                "type": exporter_type.type,
                "file_extension": exporter_type.file_extension,
                "can_export_table": exporter_type.can_export_table,
                "supported_views": exporter_type.supported_views,
                "options": options,
            }
        )
    return types


@tool_execution
def export_table(
    ctx: ToolContext,
    table_id: Annotated[int, Field(ge=1, description="The id of the table.")],
    exporter_type: Annotated[
        str,
        Field(description="The file type, one of the types of list_export_types."),
    ] = "csv",
    view_id: Annotated[
        int | None,
        Field(
            ge=1,
            description="Export what the view shows, with its filters, sorts and "
            "hidden fields. Some types need a view, see list_export_types.",
        ),
    ] = None,
    options: Annotated[
        dict[str, Any] | None,
        Field(
            description="Options of the type, like export_charset, order_by, "
            "group_by, fields, include_row_id, include_primary_field and the options "
            "listed by list_export_types."
        ),
    ] = None,
) -> dict[str, Any]:
    """
    Start exporting a table, or a view of it, to a file. The export runs in the
    background: read it with get_table_export until its state is finished, then
    use its url to download the file.
    """

    if exporter_type not in table_exporter_registry.get_types():
        raise ToolInputError(f"'{exporter_type}' is not a valid exporter type.")
    table = get_table(ctx, table_id, ExportTableOperationType.type)
    data = dict(options or {})
    if "view_id" in data or "exporter_type" in data:
        raise ToolInputError("Give view_id and exporter_type as arguments.")
    data["exporter_type"] = exporter_type
    if view_id is not None:
        data["view_id"] = view_id
    validated = _validate_options(data)
    validated.pop("view_id", None)
    view = get_view(ctx, view_id) if view_id is not None else None
    with transaction.atomic():
        job = ExportHandler.create_and_start_new_job(ctx.user, table, view, validated)
    return _serialize_export(job)


@tool_execution
def get_table_export(
    ctx: ToolContext,
    job_id: Annotated[
        int, Field(ge=1, description="The id of the export, from export_table.")
    ],
) -> dict[str, Any]:
    """
    Get the progress of a table export. When its state is finished, the url is where
    the file can be downloaded for a limited time.
    """

    job = JobHandler.get_job(ctx.user, job_id, job_model=ExportJob)
    if job.table.database.workspace_id != ctx.workspace.id:
        raise JobDoesNotExist(f"The job with id {job_id} does not exist.")
    return _serialize_export(job)
