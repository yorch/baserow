"""
The tools of the access and security features, shared by the MCP server. The audit
log tools of the workspace read the log of the workspace of the endpoint, the admin
tools read and export the log of the whole instance.
"""

from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal, Optional
from zoneinfo import ZoneInfo

from django.db.models import Q

from pydantic import BaseModel, Field, StringConstraints

from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.fields.operations import ReadFieldOperationType
from baserow.core.action.registries import action_type_registry
from baserow.core.handler import CoreHandler
from baserow.core.jobs.handler import JobHandler
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.admin import admin_tool_execution
from baserow.core.tools.errors import ToolInputError
from baserow.core.tools.management import (
    Page,
    PageSize,
    paginate,
    plain,
)

from .audit_log.constants import EXPORT_JOB_TYPE, MAX_SEARCH_DAYS
from .audit_log.handler import AuditLogHandler, check_permissions_or_raise
from .audit_log.rendering import render_description, render_type
from .field_permissions.actions import UpdateFieldPermissionsActionType
from .field_permissions.constants import ALL_ROLES
from .field_permissions.handler import FieldPermissionsHandler
from .models import AuditLogExportJob

SearchQuery = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=200),
    Field(
        description="Only entries whose actor, action type or description contains "
        "this text. A search covers at most 90 days."
    ),
]
Timestamp = Annotated[
    datetime | None, Field(description="An ISO 8601 date and time with a timezone.")
]
ActionTypes = Annotated[
    list[str] | None, Field(description="Only entries of these action types.")
]


def _check_window(from_timestamp, to_timestamp, search: bool):
    """
    :return: The window to read, a text search is limited to the last 90 days by
        default and may not cover more.
    """

    for value in (from_timestamp, to_timestamp):
        if value is not None and value.tzinfo is None:
            raise ToolInputError("Timestamps must include a timezone.")
    if (
        from_timestamp is not None
        and to_timestamp is not None
        and to_timestamp <= from_timestamp
    ):
        raise ToolInputError("to_timestamp must be after from_timestamp.")
    if search:
        to_timestamp = to_timestamp or datetime.now(timezone.utc)
        from_timestamp = from_timestamp or to_timestamp - timedelta(
            days=MAX_SEARCH_DAYS
        )
        if to_timestamp - from_timestamp > timedelta(days=MAX_SEARCH_DAYS):
            raise ToolInputError("A search can cover at most 90 days.")
    return from_timestamp, to_timestamp


def _serialize_entry(entry, tz: ZoneInfo) -> dict[str, Any]:
    return {
        "id": entry.id,
        "timestamp": entry.action_timestamp.astimezone(tz).isoformat(),
        "actor": f"{entry.actor_name} ({entry.actor_id})" if entry.actor_id else "",
        "workspace_id": entry.workspace_id,
        "action_type": entry.action_type,
        "type": render_type(entry),
        "description": render_description(entry),
    }


def _filter_text(queryset, query: str):
    return queryset.filter(
        Q(actor_name__icontains=query)
        | Q(action_type__icontains=query)
        | Q(original_action_short_descr__icontains=query)
    )


@tool_execution
def list_audit_log(
    ctx: ToolContext,
    query: Optional[SearchQuery] = None,
    user_id: Annotated[
        int | None, Field(ge=1, description="Only the actions of this user.")
    ] = None,
    action_types: ActionTypes = None,
    from_timestamp: Timestamp = None,
    to_timestamp: Timestamp = None,
    page: Page = 1,
    size: Annotated[int, Field(ge=1, le=100, description="Entries a page.")] = 50,
) -> dict[str, Any]:
    """
    List the audit log of the workspace, the newest entries first. It records who did
    what and when. Only available to workspace admins.
    """

    check_permissions_or_raise(ctx.user, ctx.workspace.id)
    from_timestamp, to_timestamp = _check_window(
        from_timestamp, to_timestamp, search=query is not None
    )
    entries = AuditLogHandler.get_entries(
        workspace_id=ctx.workspace.id,
        from_timestamp=from_timestamp,
        to_timestamp=to_timestamp,
        actor_type="auth.User" if user_id is not None else None,
        actor_id=user_id,
    )
    if action_types:
        entries = entries.filter(action_type__in=action_types)
    if query:
        entries = _filter_text(entries, query)

    offset = (page - 1) * size
    rows = list(entries[offset : offset + size + 1])
    tz = ZoneInfo(ctx.timezone or "UTC")
    return plain(
        {
            "entries": [_serialize_entry(entry, tz) for entry in rows[:size]],
            "has_more": len(rows) > size,
        }
    )


@admin_tool_execution
def admin_list_audit_log(
    ctx: ToolContext,
    query: Optional[SearchQuery] = None,
    workspace_id: Annotated[
        int | None, Field(ge=1, description="Only the log of this workspace.")
    ] = None,
    actor_id: Annotated[int | None, Field(ge=1)] = None,
    actor_type: Annotated[
        str | None, Field(description="The type of the actor, e.g. auth.User.")
    ] = None,
    action_types: ActionTypes = None,
    from_timestamp: Timestamp = None,
    to_timestamp: Timestamp = None,
    page: Page = 1,
    size: PageSize = 50,
) -> dict[str, Any]:
    """
    List the audit log of the whole instance, or of one workspace, the newest entries
    first. Only available to staff users.
    """

    if actor_id is not None and not actor_type:
        raise ToolInputError("actor_type is required when actor_id is provided.")
    from_timestamp, to_timestamp = _check_window(
        from_timestamp, to_timestamp, search=query is not None
    )
    entries = AuditLogHandler.get_entries(
        workspace_id=workspace_id,
        from_timestamp=from_timestamp,
        to_timestamp=to_timestamp,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    if action_types:
        entries = entries.filter(action_type__in=action_types)
    if query:
        entries = _filter_text(entries, query)
    tz = ZoneInfo(ctx.timezone or "UTC")
    return paginate(
        entries, page, size, lambda rows: [_serialize_entry(e, tz) for e in rows]
    )


@admin_tool_execution
def admin_export_audit_log(
    ctx: ToolContext,
    workspace_id: Annotated[int | None, Field(ge=1)] = None,
    actor_id: Annotated[int | None, Field(ge=1)] = None,
    actor_type: Annotated[str | None, Field()] = None,
    action_type: Annotated[str | None, Field()] = None,
    from_timestamp: Timestamp = None,
    to_timestamp: Timestamp = None,
    exclude_columns: Annotated[
        str,
        Field(description="Comma separated names of the columns to leave out."),
    ] = "",
) -> dict[str, Any]:
    """
    Start the export of the audit log to a CSV file, of the whole instance or of one
    workspace. Follow it with admin_get_audit_log_export. Only available to staff
    users.
    """

    if action_type and action_type not in action_type_registry.get_types():
        raise ToolInputError(f"{action_type} is not a valid action type.")
    job = JobHandler().create_and_start_job(
        ctx.user,
        EXPORT_JOB_TYPE,
        filter_workspace_id=workspace_id,
        filter_actor_id=actor_id,
        filter_actor_type=actor_type,
        filter_action_type=action_type,
        filter_from_timestamp=from_timestamp,
        filter_to_timestamp=to_timestamp,
        exclude_columns=exclude_columns,
    )
    return {"job_id": job.id, "state": job.state}


@admin_tool_execution
def admin_get_audit_log_export(
    ctx: ToolContext,
    job_id: Annotated[int, Field(ge=1, description="The id of the export job.")],
) -> dict[str, Any]:
    """
    Get the state of an audit log export. When it has finished it holds the url of the
    CSV file. Only available to staff users.
    """

    job = JobHandler().get_job(ctx.user, job_id, job_model=AuditLogExportJob)
    return {
        "job_id": job.id,
        "state": job.state,
        "progress_percentage": job.progress_percentage,
        "error": job.human_readable_error or None,
        "url": job.url if job.state == "finished" else None,
    }


class FieldPermissionSubject(BaseModel):
    subject_id: int = Field(ge=1)
    subject_type: Literal["auth.User"] = "auth.User"


def _get_field(ctx: ToolContext, field_id: int):
    field = FieldHandler().get_field(field_id)
    workspace = field.table.database.workspace
    if workspace.id != ctx.workspace.id:
        raise ToolInputError("The field does not exist in this workspace.")
    CoreHandler().check_permissions(
        ctx.user, ReadFieldOperationType.type, workspace=workspace, context=field
    )
    return field


def _serialize_permissions(result: dict) -> dict[str, Any]:
    return {
        "field_id": result["field"].id,
        "role": result["role"],
        "allow_in_forms": result["allow_in_forms"],
        "can_write_values": result.get("can_write_values"),
        "subjects": [
            {
                "subject_type": s["subject_type"],
                "subject_id": s["subject_id"],
                "name": getattr(s["subject"], "first_name", None),
            }
            for s in result["subjects"]
        ],
    }


@tool_execution
def get_field_permissions(
    ctx: ToolContext,
    field_id: Annotated[int, Field(ge=1, description="The id of the field.")],
) -> dict[str, Any]:
    """
    Get who can write the values of a field: EDITOR (everybody who can edit, the
    default), BUILDER, ADMIN, CUSTOM (the listed subjects) or NOBODY. Only available
    to workspace admins.
    """

    field = _get_field(ctx, field_id)
    return _serialize_permissions(
        FieldPermissionsHandler.get_field_permissions(ctx.user, field)
    )


@tool_execution
def update_field_permissions(
    ctx: ToolContext,
    field_id: Annotated[int, Field(ge=1, description="The id of the field.")],
    role: Annotated[
        Literal["EDITOR", "BUILDER", "ADMIN", "CUSTOM", "NOBODY"],
        Field(description="Who can write the values of the field."),
    ],
    allow_in_forms: Annotated[
        bool, Field(description="Whether form visitors can fill in the field.")
    ] = False,
    subjects: Annotated[
        list[FieldPermissionSubject] | None,
        Field(description="The people of the CUSTOM role, only for that role."),
    ] = None,
) -> dict[str, Any]:
    """
    Change who can write the values of a field. Reading it is never restricted. Only
    available to workspace admins.
    """

    if role not in ALL_ROLES:
        raise ToolInputError(f"Unknown role {role}.")
    if subjects is not None and role != "CUSTOM":
        raise ToolInputError("Subjects can only be set when the role is CUSTOM.")
    field = _get_field(ctx, field_id)
    result = action_type_registry.get_by_type(UpdateFieldPermissionsActionType).do(
        ctx.user,
        field,
        role,
        allow_in_forms,
        [s.model_dump() for s in subjects] if subjects is not None else None,
    )
    return _serialize_permissions(result)
