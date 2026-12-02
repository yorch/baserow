"""
Tools of the workspace automation features, shared by the MCP server. The automatic
snapshot schedule tools act on the workspace of the endpoint with the permission checks
of the REST API. The data scanner tools are for staff only.
"""

from typing import Annotated, Any, Literal

from django.db import transaction

from pydantic import Field

from baserow.core.action.registries import action_type_registry
from baserow.core.models import Application
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.admin import admin_tool_execution
from baserow.core.tools.applications import get_application_in_workspace
from baserow.core.tools.errors import ToolInputError
from baserow.core.tools.management import Page, PageSize, paginate, plain

from .api.scanner.serializers import DataScanResultSerializer, DataScanSerializer
from .api.snapshots.serializers import (
    AutomaticSnapshotOverviewSerializer,
    AutomaticSnapshotScheduleSerializer,
    AutomaticSnapshotWorkspaceSchedulesSerializer,
)
from .scanner.actions import (
    CreateDataScanActionType,
    DeleteDataScanActionType,
    UpdateDataScanActionType,
)
from .scanner.constants import PATTERN_MAX_LENGTH
from .scanner.exceptions import DataScanInvalid
from .scanner.handler import DataScanHandler
from .snapshots.actions import (
    CreateApplicationAutomaticSnapshotScheduleActionType,
    CreateWorkspaceAutomaticSnapshotScheduleActionType,
    DeleteApplicationAutomaticSnapshotScheduleActionType,
    DeleteWorkspaceAutomaticSnapshotScheduleActionType,
    UpdateApplicationAutomaticSnapshotScheduleActionType,
    UpdateWorkspaceAutomaticSnapshotScheduleActionType,
)
from .snapshots.service import AutomaticSnapshotScheduleService

Interval = Literal["MINUTE", "HOUR", "DAY", "WEEK", "MONTH"]
ScanType = Literal["pattern", "list_of_values", "list_table"]
ScanFrequency = Literal["manual", "hourly", "daily", "weekly"]

OptionalApplicationId = Annotated[
    int | None,
    Field(
        ge=1,
        description="The id of the application the schedule is for. Leave it out for "
        "the default schedule of the workspace, which every application without a "
        "schedule of its own follows.",
    ),
]
Enabled = Annotated[bool | None, Field(description="Whether the schedule runs.")]
Timezone = Annotated[
    str | None,
    Field(max_length=255, description="An IANA timezone name, like Europe/Amsterdam."),
]
Minute = Annotated[
    int | None,
    Field(
        ge=0,
        le=59,
        description="The minute of the hour. For the MINUTE interval it is the "
        "number of minutes between runs.",
    ),
]
Hour = Annotated[int | None, Field(ge=0, le=23, description="The hour of the day.")]
DayOfWeek = Annotated[
    int | None, Field(ge=0, le=6, description="The day of the week, 0 is Monday.")
]
DayOfMonth = Annotated[
    int | None, Field(ge=1, le=31, description="The day of the month.")
]
ScanId = Annotated[int, Field(ge=1, description="The id of the data scan.")]


def _given(**values: Any) -> dict[str, Any]:
    """Only the values that were given."""

    return {key: value for key, value in values.items() if value is not None}


def _application(ctx: ToolContext, application_id: int | None) -> Application | None:
    """
    :return: The application, or None for the default schedule of the workspace.
    :raises ApplicationDoesNotExist: When the application isn't one of the workspace
        or is hidden from the user.
    """

    if application_id is None:
        return None
    return get_application_in_workspace(ctx, application_id, Application)


@tool_execution
def get_automatic_snapshot_schedule(
    ctx: ToolContext, application_id: OptionalApplicationId = None
) -> dict[str, Any]:
    """
    Get how an application is snapshotted automatically: its own schedule, the
    workspace default it follows and the last run. Without an application, get the
    default schedule of the workspace and the own schedules of its applications.
    Only available to workspace admins.
    """

    service = AutomaticSnapshotScheduleService()
    if application_id is None:
        data = service.get_workspace_schedules(ctx.user, ctx.workspace.id)
        return plain(AutomaticSnapshotWorkspaceSchedulesSerializer(data).data)
    _application(ctx, application_id)
    overview = service.get_application_overview(ctx.user, application_id)
    return plain(AutomaticSnapshotOverviewSerializer(overview).data)


@tool_execution
def create_automatic_snapshot_schedule(
    ctx: ToolContext,
    interval: Annotated[Interval, Field(description="How often it runs.")],
    application_id: OptionalApplicationId = None,
    enabled: Enabled = None,
    timezone: Timezone = None,
    minute: Minute = None,
    hour: Hour = None,
    day_of_week: DayOfWeek = None,
    day_of_month: DayOfMonth = None,
) -> dict[str, Any]:
    """
    Give an application its own automatic snapshot schedule, or create the default
    schedule of the workspace when no application is given. Fails when there is one
    already. Only available to workspace admins.
    """

    data = _given(
        interval=interval,
        enabled=enabled,
        timezone=timezone,
        minute=minute,
        hour=hour,
        day_of_week=day_of_week,
        day_of_month=day_of_month,
    )
    service = AutomaticSnapshotScheduleService()
    application = _application(ctx, application_id)
    with transaction.atomic():
        if application is None:
            workspace = service.get_workspace_for_update(ctx.user, ctx.workspace.id)
            schedule = action_type_registry.get_by_type(
                CreateWorkspaceAutomaticSnapshotScheduleActionType
            ).do(ctx.user, workspace, data)
        else:
            application = service.get_application_for_update(ctx.user, application.id)
            schedule = action_type_registry.get_by_type(
                CreateApplicationAutomaticSnapshotScheduleActionType
            ).do(ctx.user, application, data)
    return plain(AutomaticSnapshotScheduleSerializer(schedule).data)


@tool_execution
def update_automatic_snapshot_schedule(
    ctx: ToolContext,
    application_id: OptionalApplicationId = None,
    interval: Annotated[
        Interval | None, Field(description="How often it runs.")
    ] = None,
    enabled: Enabled = None,
    timezone: Timezone = None,
    minute: Minute = None,
    hour: Hour = None,
    day_of_week: DayOfWeek = None,
    day_of_month: DayOfMonth = None,
) -> dict[str, Any]:
    """
    Change the own automatic snapshot schedule of an application, or the default
    schedule of the workspace when no application is given. Only the given values
    change. Only available to workspace admins.
    """

    data = _given(
        interval=interval,
        enabled=enabled,
        timezone=timezone,
        minute=minute,
        hour=hour,
        day_of_week=day_of_week,
        day_of_month=day_of_month,
    )
    if not data:
        raise ToolInputError("Give at least one value to change.")
    service = AutomaticSnapshotScheduleService()
    application = _application(ctx, application_id)
    with transaction.atomic():
        if application is None:
            workspace = service.get_workspace_for_update(ctx.user, ctx.workspace.id)
            schedule = action_type_registry.get_by_type(
                UpdateWorkspaceAutomaticSnapshotScheduleActionType
            ).do(ctx.user, workspace, data)
        else:
            application = service.get_application_for_update(ctx.user, application.id)
            schedule = action_type_registry.get_by_type(
                UpdateApplicationAutomaticSnapshotScheduleActionType
            ).do(ctx.user, application, data)
    return plain(AutomaticSnapshotScheduleSerializer(schedule).data)


@tool_execution
def delete_automatic_snapshot_schedule(
    ctx: ToolContext, application_id: OptionalApplicationId = None
) -> dict[str, Any]:
    """
    Delete the own schedule of an application, so it follows the workspace default
    again, or the default schedule of the workspace when no application is given. The
    snapshots already created are kept. Only available to workspace admins.
    """

    service = AutomaticSnapshotScheduleService()
    application = _application(ctx, application_id)
    with transaction.atomic():
        if application is None:
            workspace = service.get_workspace_for_update(ctx.user, ctx.workspace.id)
            action_type_registry.get_by_type(
                DeleteWorkspaceAutomaticSnapshotScheduleActionType
            ).do(ctx.user, workspace)
        else:
            application = service.get_application_for_update(ctx.user, application.id)
            action_type_registry.get_by_type(
                DeleteApplicationAutomaticSnapshotScheduleActionType
            ).do(ctx.user, application)
    return {"deleted": True, "application_id": application_id}


# Data scanner, staff only.


def _raise_invalid(error: DataScanInvalid):
    raise ToolInputError(f"{error.field}: {error.message}") from error


@admin_tool_execution
def admin_list_data_scans(
    ctx: ToolContext,
    search: Annotated[
        str | None, Field(max_length=200, description="Only scans whose name has it.")
    ] = None,
    page: Page = 1,
    size: PageSize = 50,
) -> dict[str, Any]:
    """
    List the data scans of the instance, which search the data of the workspaces for
    patterns, values or the values of a table.
    """

    queryset = (
        DataScanHandler()
        .get_scans()
        .prefetch_related("workspaces", "list_items")
        .select_related("source_table__database")
        .order_by("-created_on", "-id")
    )
    if search:
        queryset = queryset.filter(name__icontains=search)
    return paginate(
        queryset, page, size, lambda scans: DataScanSerializer(scans, many=True).data
    )


@admin_tool_execution
def admin_create_data_scan(
    ctx: ToolContext,
    name: Annotated[str, Field(min_length=1, max_length=255)],
    scan_type: Annotated[
        ScanType,
        Field(
            description="pattern uses the pattern, list_of_values the list_items and "
            "list_table the values of the source field."
        ),
    ],
    pattern: Annotated[
        str | None,
        Field(
            max_length=PATTERN_MAX_LENGTH,
            description="For a pattern scan. A is a letter, D a digit, X any "
            "character. A backslash matches one of those characters literally.",
        ),
    ] = None,
    frequency: ScanFrequency = "manual",
    scan_all_workspaces: bool = True,
    workspace_ids: Annotated[
        list[int] | None, Field(description="The workspaces to scan, if not all.")
    ] = None,
    list_items: Annotated[
        list[Annotated[str, Field(max_length=10000)]] | None,
        Field(description="The values to look for in a list_of_values scan."),
    ] = None,
    source_table_id: int | None = None,
    source_field_id: int | None = None,
    whole_words: bool = True,
) -> dict[str, Any]:
    """Create a data scan. It runs on its frequency, or when it is run manually."""

    try:
        with transaction.atomic():
            scan = action_type_registry.get_by_type(CreateDataScanActionType).do(
                ctx.user,
                name=name,
                scan_type=scan_type,
                pattern=pattern,
                frequency=frequency,
                scan_all_workspaces=scan_all_workspaces,
                workspace_ids=workspace_ids or [],
                list_items=list_items or [],
                source_table_id=source_table_id,
                source_field_id=source_field_id,
                whole_words=whole_words,
            )
    except DataScanInvalid as error:
        _raise_invalid(error)
    return plain(DataScanSerializer(DataScanHandler().get_scan(scan.id)).data)


@admin_tool_execution
def admin_update_data_scan(
    ctx: ToolContext,
    scan_id: ScanId,
    name: Annotated[str | None, Field(min_length=1, max_length=255)] = None,
    scan_type: ScanType | None = None,
    pattern: Annotated[str | None, Field(max_length=PATTERN_MAX_LENGTH)] = None,
    frequency: ScanFrequency | None = None,
    scan_all_workspaces: bool | None = None,
    workspace_ids: list[int] | None = None,
    list_items: list[Annotated[str, Field(max_length=10000)]] | None = None,
    source_table_id: int | None = None,
    source_field_id: int | None = None,
    whole_words: bool | None = None,
) -> dict[str, Any]:
    """
    Change a data scan that isn't running. Only the given values change. The results
    that can't belong to the changed scan are deleted.
    """

    values = _given(
        name=name,
        scan_type=scan_type,
        pattern=pattern,
        frequency=frequency,
        scan_all_workspaces=scan_all_workspaces,
        workspace_ids=workspace_ids,
        list_items=list_items,
        source_table_id=source_table_id,
        source_field_id=source_field_id,
        whole_words=whole_words,
    )
    if not values:
        raise ToolInputError("Give at least one value to change.")
    handler = DataScanHandler()
    scan = handler.get_scan(scan_id)
    try:
        with transaction.atomic():
            action_type_registry.get_by_type(UpdateDataScanActionType).do(
                ctx.user, scan, **values
            )
    except DataScanInvalid as error:
        _raise_invalid(error)
    return plain(DataScanSerializer(handler.get_scan(scan_id)).data)


@admin_tool_execution
def admin_delete_data_scan(ctx: ToolContext, scan_id: ScanId) -> dict[str, Any]:
    """Delete a data scan that isn't running, together with its results."""

    scan = DataScanHandler().get_scan(scan_id)
    with transaction.atomic():
        action_type_registry.get_by_type(DeleteDataScanActionType).do(ctx.user, scan)
    return {"deleted": True, "scan_id": scan_id}


@admin_tool_execution
def admin_run_data_scan(ctx: ToolContext, scan_id: ScanId) -> dict[str, Any]:
    """
    Start a run of the data scan in the background. Read the results with
    admin_list_data_scan_results once the scan has finished.
    """

    handler = DataScanHandler()
    scan = handler.get_scan(scan_id)
    with transaction.atomic():
        handler.trigger_scan(scan)
    return plain(DataScanSerializer(handler.get_scan(scan_id)).data)


@admin_tool_execution
def admin_list_data_scan_results(
    ctx: ToolContext,
    scan_id: Annotated[
        int | None, Field(ge=1, description="Only the results of this scan.")
    ] = None,
    search: Annotated[
        str | None, Field(max_length=200, description="Only matching values with it.")
    ] = None,
    page: Page = 1,
    size: PageSize = 50,
) -> dict[str, Any]:
    """
    List what the data scans found, the newest first: the matched value and where it
    is, down to the row.
    """

    queryset = DataScanHandler().get_results().order_by("-first_identified_on", "-id")
    if scan_id is not None:
        queryset = queryset.filter(scan_id=scan_id)
    if search:
        queryset = queryset.filter(matched_value__icontains=search)
    return paginate(
        queryset,
        page,
        size,
        lambda results: DataScanResultSerializer(results, many=True).data,
    )


@admin_tool_execution
def admin_resolve_data_scan_result(
    ctx: ToolContext,
    result_id: Annotated[int, Field(ge=1, description="The id of the result.")],
) -> dict[str, Any]:
    """
    Resolve a result of a data scan by deleting it. A later run of the scan finds it
    again if the data still matches.
    """

    handler = DataScanHandler()
    handler.delete_result(handler.get_result(result_id))
    return {"resolved": True, "result_id": result_id}
