from django.db import transaction
from django.utils import translation

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.status import HTTP_202_ACCEPTED
from rest_framework.views import APIView

from baserow.api.decorators import map_exceptions
from baserow.api.errors import ERROR_GROUP_DOES_NOT_EXIST, ERROR_USER_NOT_IN_GROUP
from baserow.api.jobs.errors import ERROR_MAX_JOB_COUNT_EXCEEDED
from baserow.api.jobs.serializers import JobSerializer
from baserow.api.pagination import PageNumberPaginationWithApproximateCount
from baserow.api.schemas import get_error_schema
from baserow.api.utils import validate_data
from baserow.contrib.access_security.audit_log.constants import (
    EXPORT_JOB_TYPE,
    WORKSPACE_LESS_ACTION_TYPES,
)
from baserow.contrib.access_security.audit_log.handler import (
    AuditLogHandler,
    check_permissions_or_raise,
)
from baserow.core.action.registries import action_type_registry
from baserow.core.exceptions import UserNotInWorkspace, WorkspaceDoesNotExist
from baserow.core.jobs.exceptions import MaxJobCountExceeded
from baserow.core.jobs.handler import JobHandler
from baserow.core.jobs.registries import job_type_registry
from baserow.core.subject_options import SubjectOptionsHandler
from baserow.core.user.utils import get_actor_language

from .serializers import (
    ActionTypeOptionSerializer,
    ActionTypesQuerySerializer,
    ActorOptionSerializer,
    ActorsQuerySerializer,
    AuditLogEntrySerializer,
    AuditLogQuerySerializer,
)

TAG = "Audit log"

EXCEPTIONS = {
    WorkspaceDoesNotExist: ERROR_GROUP_DOES_NOT_EXIST,
    UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
}

WORKSPACE_PARAMETER = OpenApiParameter(
    name="workspace_id",
    location=OpenApiParameter.QUERY,
    type=OpenApiTypes.INT,
    description="Only the log of this workspace. Without it the whole instance is "
    "returned, which is only allowed to staff.",
)
PAGINATION_PARAMETERS = [
    OpenApiParameter(
        name="page", location=OpenApiParameter.QUERY, type=OpenApiTypes.INT
    ),
    OpenApiParameter(
        name="size", location=OpenApiParameter.QUERY, type=OpenApiTypes.INT
    ),
]
ERRORS = {
    400: get_error_schema(["ERROR_USER_NOT_IN_GROUP", "ERROR_REQUEST_BODY_VALIDATION"]),
    404: get_error_schema(["ERROR_GROUP_DOES_NOT_EXIST"]),
}


class AuditLogView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            WORKSPACE_PARAMETER,
            *PAGINATION_PARAMETERS,
            OpenApiParameter(
                name="sorts", location=OpenApiParameter.QUERY, type=OpenApiTypes.STR
            ),
            OpenApiParameter(
                name="user_id", location=OpenApiParameter.QUERY, type=OpenApiTypes.INT
            ),
            OpenApiParameter(
                name="actor_id", location=OpenApiParameter.QUERY, type=OpenApiTypes.INT
            ),
            OpenApiParameter(
                name="actor_type",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
            ),
            OpenApiParameter(
                name="action_type",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
            ),
            OpenApiParameter(
                name="from_timestamp",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.DATETIME,
            ),
            OpenApiParameter(
                name="to_timestamp",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.DATETIME,
            ),
        ],
        tags=[TAG],
        operation_id="audit_log_list",
        description="Lists the entries of the audit log.",
        responses={200: AuditLogEntrySerializer(many=True), **ERRORS},
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request) -> Response:
        query = validate_data(
            AuditLogQuerySerializer, request.GET, return_validated=True
        )
        check_permissions_or_raise(request.user, query.get("workspace_id"))

        entries = AuditLogHandler.get_entries(
            workspace_id=query.get("workspace_id"),
            action_type=query.get("action_type"),
            from_timestamp=query.get("from_timestamp"),
            to_timestamp=query.get("to_timestamp"),
            actor_type=query.get("actor_type"),
            actor_id=query.get("actor_id"),
        )
        if query["sorts"] == "timestamp":
            entries = entries.order_by("action_timestamp", "id")

        paginator = PageNumberPaginationWithApproximateCount()
        page = paginator.paginate_queryset(entries, request, view=self)
        # The texts are written in the language of the reader.
        with translation.override(get_actor_language(request.user)):
            data = AuditLogEntrySerializer(page, many=True).data
        return paginator.get_paginated_response(data)


class AuditLogActorsView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            WORKSPACE_PARAMETER,
            *PAGINATION_PARAMETERS,
            OpenApiParameter(
                name="search", location=OpenApiParameter.QUERY, type=OpenApiTypes.STR
            ),
        ],
        tags=[TAG],
        operation_id="audit_log_actors",
        description="Lists the actors that can be used to filter the audit log, "
        "including the ones that were deleted or left the workspace.",
        responses={200: ActorOptionSerializer(many=True), **ERRORS},
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request) -> Response:
        query = validate_data(ActorsQuerySerializer, request.GET, return_validated=True)
        workspace = check_permissions_or_raise(request.user, query.get("workspace_id"))
        queryset = SubjectOptionsHandler.get_historical_options(
            workspace, search=query["search"], subject_types={"auth.User"}
        )

        class Pagination(PageNumberPaginationWithApproximateCount):
            page_size = 20
            max_page_size = 100

        paginator = Pagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            ActorOptionSerializer(page, many=True).data
        )


class AuditLogActionTypesView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            WORKSPACE_PARAMETER,
            OpenApiParameter(
                name="search", location=OpenApiParameter.QUERY, type=OpenApiTypes.STR
            ),
        ],
        tags=[TAG],
        operation_id="audit_log_action_types",
        description="Lists the action types that can be used to filter the audit log.",
        responses={200: ActionTypeOptionSerializer(many=True), **ERRORS},
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request) -> Response:
        query = validate_data(
            ActionTypesQuerySerializer, request.GET, return_validated=True
        )
        check_permissions_or_raise(request.user, query.get("workspace_id"))
        search = query["search"].lower()
        with translation.override(get_actor_language(request.user)):
            options = [
                {"id": action_type.type, "value": action_type.get_short_description()}
                for action_type in action_type_registry.get_all()
                if not (
                    query.get("workspace_id") is not None
                    and action_type.type in WORKSPACE_LESS_ACTION_TYPES
                )
            ]
        options = sorted(
            (o for o in options if search in o["value"].lower()),
            key=lambda o: o["value"],
        )
        return Response(
            {
                "count": len(options),
                "next": None,
                "previous": None,
                "results": ActionTypeOptionSerializer(options, many=True).data,
            }
        )


class AuditLogExportView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        tags=[TAG],
        operation_id="async_audit_log_export",
        description="Starts the export of the audit log to a CSV file. The job can "
        "be followed with the jobs endpoint.",
        request=job_type_registry.get(EXPORT_JOB_TYPE).request_serializer_class,
        responses={
            202: job_type_registry.get(EXPORT_JOB_TYPE).response_serializer_class,
            400: get_error_schema(
                [
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_MAX_JOB_COUNT_EXCEEDED",
                    "ERROR_USER_NOT_IN_GROUP",
                ]
            ),
            404: get_error_schema(["ERROR_GROUP_DOES_NOT_EXIST"]),
        },
    )
    @transaction.atomic
    @map_exceptions({**EXCEPTIONS, MaxJobCountExceeded: ERROR_MAX_JOB_COUNT_EXCEEDED})
    def post(self, request: Request) -> Response:
        job_type = job_type_registry.get(EXPORT_JOB_TYPE)
        data = validate_data(
            job_type.request_serializer_class, request.data, return_validated=True
        )
        job = JobHandler().create_and_start_job(request.user, EXPORT_JOB_TYPE, **data)
        serializer = job_type.get_serializer(
            job, JobSerializer, context={"request": request}
        )
        return Response(serializer.data, status=HTTP_202_ACCEPTED)
