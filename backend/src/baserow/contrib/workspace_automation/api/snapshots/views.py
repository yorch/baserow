from django.db import transaction

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.status import HTTP_204_NO_CONTENT
from rest_framework.views import APIView

from baserow.api.applications.errors import (
    ERROR_APPLICATION_DOES_NOT_EXIST,
    ERROR_APPLICATION_OPERATION_NOT_SUPPORTED,
)
from baserow.api.decorators import map_exceptions, validate_body
from baserow.api.errors import ERROR_GROUP_DOES_NOT_EXIST, ERROR_USER_NOT_IN_GROUP
from baserow.api.schemas import get_error_schema
from baserow.contrib.workspace_automation.snapshots.actions import (
    CreateApplicationAutomaticSnapshotScheduleActionType,
    CreateWorkspaceAutomaticSnapshotScheduleActionType,
    DeleteApplicationAutomaticSnapshotScheduleActionType,
    DeleteWorkspaceAutomaticSnapshotScheduleActionType,
    UpdateApplicationAutomaticSnapshotScheduleActionType,
    UpdateWorkspaceAutomaticSnapshotScheduleActionType,
)
from baserow.contrib.workspace_automation.snapshots.exceptions import (
    AutomaticSnapshotScheduleAlreadyExists,
    AutomaticSnapshotScheduleDoesNotExist,
    AutomaticSnapshotScheduleIntervalTooShort,
    AutomaticSnapshotScheduleInvalid,
)
from baserow.contrib.workspace_automation.snapshots.service import (
    AutomaticSnapshotScheduleService,
)
from baserow.core.action.registries import action_type_registry
from baserow.core.exceptions import (
    ApplicationDoesNotExist,
    ApplicationOperationNotSupported,
    UserNotInWorkspace,
    WorkspaceDoesNotExist,
)

from .errors import (
    ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_ALREADY_EXISTS,
    ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_DOES_NOT_EXIST,
    ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_INTERVAL_TOO_SHORT,
    ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_INVALID,
)
from .serializers import (
    AutomaticSnapshotBulkSerializer,
    AutomaticSnapshotOverviewSerializer,
    AutomaticSnapshotScheduleCreateSerializer,
    AutomaticSnapshotScheduleSerializer,
    AutomaticSnapshotScheduleUpdateSerializer,
    AutomaticSnapshotWorkspaceSchedulesSerializer,
)

TAG = "Automatic snapshots"

EXCEPTIONS = {
    UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
    WorkspaceDoesNotExist: ERROR_GROUP_DOES_NOT_EXIST,
    ApplicationDoesNotExist: ERROR_APPLICATION_DOES_NOT_EXIST,
    ApplicationOperationNotSupported: ERROR_APPLICATION_OPERATION_NOT_SUPPORTED,
    AutomaticSnapshotScheduleDoesNotExist: ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_DOES_NOT_EXIST,
    AutomaticSnapshotScheduleAlreadyExists: ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_ALREADY_EXISTS,
    AutomaticSnapshotScheduleIntervalTooShort: ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_INTERVAL_TOO_SHORT,
    AutomaticSnapshotScheduleInvalid: ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_INVALID,
}

ERRORS_400 = [
    "ERROR_USER_NOT_IN_GROUP",
    "ERROR_REQUEST_BODY_VALIDATION",
    "ERROR_APPLICATION_OPERATION_NOT_SUPPORTED",
    "ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_ALREADY_EXISTS",
    "ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_INTERVAL_TOO_SHORT",
    "ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_INVALID",
]
ERRORS_404 = [
    "ERROR_APPLICATION_DOES_NOT_EXIST",
    "ERROR_GROUP_DOES_NOT_EXIST",
    "ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_DOES_NOT_EXIST",
]

APPLICATION_PARAMETER = OpenApiParameter(
    name="application_id",
    location=OpenApiParameter.PATH,
    type=OpenApiTypes.INT,
    description="The id of the application.",
)
WORKSPACE_PARAMETER = OpenApiParameter(
    name="workspace_id",
    location=OpenApiParameter.PATH,
    type=OpenApiTypes.INT,
    description="The id of the workspace.",
)


class ApplicationAutomaticSnapshotScheduleView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[APPLICATION_PARAMETER],
        tags=[TAG],
        operation_id="get_application_automatic_snapshot_schedule",
        description="Returns how the application is snapshotted automatically: its "
        "own schedule, the workspace default it follows, and the last run.",
        responses={
            200: AutomaticSnapshotOverviewSerializer,
            400: get_error_schema(ERRORS_400),
            404: get_error_schema(ERRORS_404),
        },
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request, application_id: int) -> Response:
        overview = AutomaticSnapshotScheduleService().get_application_overview(
            request.user, application_id
        )
        return Response(AutomaticSnapshotOverviewSerializer(overview).data)

    @extend_schema(
        parameters=[APPLICATION_PARAMETER],
        tags=[TAG],
        operation_id="create_application_automatic_snapshot_schedule",
        description="Gives the application its own automatic snapshot schedule.",
        request=AutomaticSnapshotScheduleCreateSerializer,
        responses={
            200: AutomaticSnapshotScheduleSerializer,
            400: get_error_schema(ERRORS_400),
            404: get_error_schema(ERRORS_404),
        },
    )
    @transaction.atomic
    @map_exceptions(EXCEPTIONS)
    @validate_body(AutomaticSnapshotScheduleCreateSerializer, return_validated=True)
    def post(self, request: Request, data, application_id: int) -> Response:
        application = AutomaticSnapshotScheduleService().get_application_for_update(
            request.user, application_id
        )
        schedule = action_type_registry.get_by_type(
            CreateApplicationAutomaticSnapshotScheduleActionType
        ).do(request.user, application, data)
        return Response(AutomaticSnapshotScheduleSerializer(schedule).data)

    @extend_schema(
        parameters=[APPLICATION_PARAMETER],
        tags=[TAG],
        operation_id="update_application_automatic_snapshot_schedule",
        description="Updates the own automatic snapshot schedule of the application.",
        request=AutomaticSnapshotScheduleUpdateSerializer,
        responses={
            200: AutomaticSnapshotScheduleSerializer,
            400: get_error_schema(ERRORS_400),
            404: get_error_schema(ERRORS_404),
        },
    )
    @transaction.atomic
    @map_exceptions(EXCEPTIONS)
    @validate_body(
        AutomaticSnapshotScheduleUpdateSerializer, partial=True, return_validated=True
    )
    def patch(self, request: Request, data, application_id: int) -> Response:
        application = AutomaticSnapshotScheduleService().get_application_for_update(
            request.user, application_id
        )
        schedule = action_type_registry.get_by_type(
            UpdateApplicationAutomaticSnapshotScheduleActionType
        ).do(request.user, application, data)
        return Response(AutomaticSnapshotScheduleSerializer(schedule).data)

    @extend_schema(
        parameters=[APPLICATION_PARAMETER],
        tags=[TAG],
        operation_id="delete_application_automatic_snapshot_schedule",
        description="Deletes the own schedule, so the application follows the "
        "workspace default again. The snapshots already created are kept.",
        responses={
            204: None,
            400: get_error_schema(ERRORS_400),
            404: get_error_schema(ERRORS_404),
        },
    )
    @transaction.atomic
    @map_exceptions(EXCEPTIONS)
    def delete(self, request: Request, application_id: int) -> Response:
        application = AutomaticSnapshotScheduleService().get_application_for_update(
            request.user, application_id
        )
        action_type_registry.get_by_type(
            DeleteApplicationAutomaticSnapshotScheduleActionType
        ).do(request.user, application)
        return Response(status=HTTP_204_NO_CONTENT)


class WorkspaceAutomaticSnapshotScheduleView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[WORKSPACE_PARAMETER],
        tags=[TAG],
        operation_id="get_workspace_automatic_snapshot_schedules",
        description="Returns the default schedule of the workspace and the own "
        "schedules of the applications the user can see.",
        responses={
            200: AutomaticSnapshotWorkspaceSchedulesSerializer,
            400: get_error_schema(ERRORS_400),
            404: get_error_schema(ERRORS_404),
        },
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request, workspace_id: int) -> Response:
        data = AutomaticSnapshotScheduleService().get_workspace_schedules(
            request.user, workspace_id
        )
        return Response(AutomaticSnapshotWorkspaceSchedulesSerializer(data).data)

    @extend_schema(
        parameters=[WORKSPACE_PARAMETER],
        tags=[TAG],
        operation_id="create_workspace_automatic_snapshot_schedule",
        description="Creates the default schedule of the workspace, which the "
        "applications without a schedule of their own follow.",
        request=AutomaticSnapshotScheduleCreateSerializer,
        responses={
            200: AutomaticSnapshotScheduleSerializer,
            400: get_error_schema(ERRORS_400),
            404: get_error_schema(ERRORS_404),
        },
    )
    @transaction.atomic
    @map_exceptions(EXCEPTIONS)
    @validate_body(AutomaticSnapshotScheduleCreateSerializer, return_validated=True)
    def post(self, request: Request, data, workspace_id: int) -> Response:
        workspace = AutomaticSnapshotScheduleService().get_workspace_for_update(
            request.user, workspace_id
        )
        schedule = action_type_registry.get_by_type(
            CreateWorkspaceAutomaticSnapshotScheduleActionType
        ).do(request.user, workspace, data)
        return Response(AutomaticSnapshotScheduleSerializer(schedule).data)

    @extend_schema(
        parameters=[WORKSPACE_PARAMETER],
        tags=[TAG],
        operation_id="update_workspace_automatic_snapshot_schedule",
        description="Updates the default schedule of the workspace.",
        request=AutomaticSnapshotScheduleUpdateSerializer,
        responses={
            200: AutomaticSnapshotScheduleSerializer,
            400: get_error_schema(ERRORS_400),
            404: get_error_schema(ERRORS_404),
        },
    )
    @transaction.atomic
    @map_exceptions(EXCEPTIONS)
    @validate_body(
        AutomaticSnapshotScheduleUpdateSerializer, partial=True, return_validated=True
    )
    def patch(self, request: Request, data, workspace_id: int) -> Response:
        workspace = AutomaticSnapshotScheduleService().get_workspace_for_update(
            request.user, workspace_id
        )
        schedule = action_type_registry.get_by_type(
            UpdateWorkspaceAutomaticSnapshotScheduleActionType
        ).do(request.user, workspace, data)
        return Response(AutomaticSnapshotScheduleSerializer(schedule).data)

    @extend_schema(
        parameters=[WORKSPACE_PARAMETER],
        tags=[TAG],
        operation_id="delete_workspace_automatic_snapshot_schedule",
        description="Deletes the default schedule of the workspace. The snapshots "
        "already created are kept.",
        responses={
            204: None,
            400: get_error_schema(ERRORS_400),
            404: get_error_schema(ERRORS_404),
        },
    )
    @transaction.atomic
    @map_exceptions(EXCEPTIONS)
    def delete(self, request: Request, workspace_id: int) -> Response:
        workspace = AutomaticSnapshotScheduleService().get_workspace_for_update(
            request.user, workspace_id
        )
        action_type_registry.get_by_type(
            DeleteWorkspaceAutomaticSnapshotScheduleActionType
        ).do(request.user, workspace)
        return Response(status=HTTP_204_NO_CONTENT)


class WorkspaceAutomaticSnapshotScheduleBulkView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[WORKSPACE_PARAMETER],
        tags=[TAG],
        operation_id="bulk_workspace_automatic_snapshot_schedules",
        description="Applies one schedule to many applications, or resets them to "
        "follow the workspace default. Everything is changed or nothing is.",
        request=AutomaticSnapshotBulkSerializer,
        responses={
            204: None,
            400: get_error_schema(ERRORS_400),
            404: get_error_schema(ERRORS_404),
        },
    )
    @transaction.atomic
    @map_exceptions(EXCEPTIONS)
    @validate_body(AutomaticSnapshotBulkSerializer, return_validated=True)
    def post(self, request: Request, data, workspace_id: int) -> Response:
        AutomaticSnapshotScheduleService().bulk(
            request.user,
            workspace_id,
            data["application_ids"],
            data["action"],
            data.get("schedule"),
        )
        return Response(status=HTTP_204_NO_CONTENT)
