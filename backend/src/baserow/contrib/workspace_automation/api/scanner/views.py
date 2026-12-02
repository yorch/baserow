from django.db import transaction

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAdminUser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.status import HTTP_202_ACCEPTED, HTTP_204_NO_CONTENT
from rest_framework.views import APIView

from baserow.api.admin.views import AdminListingView
from baserow.api.decorators import map_exceptions, validate_body
from baserow.api.errors import ERROR_GROUP_DOES_NOT_EXIST
from baserow.api.exceptions import RequestBodyValidationException
from baserow.api.jobs.errors import ERROR_MAX_JOB_COUNT_EXCEEDED
from baserow.api.jobs.serializers import JobSerializer
from baserow.api.schemas import get_error_schema
from baserow.api.utils import validate_data
from baserow.contrib.workspace_automation.scanner.actions import (
    CreateDataScanActionType,
    DeleteDataScanActionType,
    UpdateDataScanActionType,
)
from baserow.contrib.workspace_automation.scanner.constants import EXPORT_JOB_TYPE
from baserow.contrib.workspace_automation.scanner.exceptions import (
    DataScanAlreadyRunning,
    DataScanDoesNotExist,
    DataScanInvalid,
    DataScanResultDoesNotExist,
)
from baserow.contrib.workspace_automation.scanner.handler import DataScanHandler
from baserow.core.action.registries import action_type_registry
from baserow.core.exceptions import WorkspaceDoesNotExist
from baserow.core.handler import CoreHandler
from baserow.core.jobs.exceptions import MaxJobCountExceeded
from baserow.core.jobs.handler import JobHandler
from baserow.core.jobs.registries import job_type_registry

from .errors import (
    ERROR_DATA_SCAN_ALREADY_RUNNING,
    ERROR_DATA_SCAN_DOES_NOT_EXIST,
    ERROR_DATA_SCAN_RESULT_DOES_NOT_EXIST,
)
from .serializers import (
    DataScanResultSerializer,
    DataScanSerializer,
    DataScanUpdateSerializer,
    DataScanWriteSerializer,
    WorkspaceStructureDatabaseSerializer,
)

TAG = "Admin data scanner"

EXCEPTIONS = {
    DataScanDoesNotExist: ERROR_DATA_SCAN_DOES_NOT_EXIST,
    DataScanAlreadyRunning: ERROR_DATA_SCAN_ALREADY_RUNNING,
    DataScanResultDoesNotExist: ERROR_DATA_SCAN_RESULT_DOES_NOT_EXIST,
    WorkspaceDoesNotExist: ERROR_GROUP_DOES_NOT_EXIST,
}

SCAN_PARAMETER = OpenApiParameter(
    name="scan_id",
    location=OpenApiParameter.PATH,
    type=OpenApiTypes.INT,
    description="The id of the data scan.",
)


def raise_invalid(error: DataScanInvalid):
    """
    Turns an invalid combination of values into a validation error of the body.
    """

    raise RequestBodyValidationException(
        {error.field: [{"error": error.message, "code": "invalid"}]}
    )


class DataScansView(AdminListingView):
    serializer_class = DataScanSerializer
    search_fields = ["name"]
    sort_field_mapping = {
        "name": "name",
        "scan_type": "scan_type",
        "frequency": "frequency",
        "created_on": "created_on",
    }
    default_order_by = "-created_on"
    sort_tie_breakers = ("-id",)

    def get_queryset(self, request):
        return (
            DataScanHandler()
            .get_scans()
            .prefetch_related("workspaces", "list_items")
            .select_related("source_table__database")
        )

    @extend_schema(
        tags=[TAG],
        operation_id="admin_data_scanner_list_scans",
        description="Lists the data scans, if the requesting user is staff.",
        **AdminListingView.get_extend_schema_parameters(
            "data scans", DataScanSerializer, search_fields, sort_field_mapping
        ),
    )
    def get(self, request):
        return super().get(request)

    @extend_schema(
        tags=[TAG],
        operation_id="admin_data_scanner_create_scan",
        description="Creates a data scan, if the requesting user is staff.",
        request=DataScanWriteSerializer,
        responses={
            200: DataScanSerializer,
            400: get_error_schema(["ERROR_REQUEST_BODY_VALIDATION"]),
        },
    )
    @transaction.atomic
    @validate_body(DataScanWriteSerializer, return_validated=True)
    def post(self, request: Request, data) -> Response:
        try:
            scan = action_type_registry.get_by_type(CreateDataScanActionType).do(
                request.user, **data
            )
        except DataScanInvalid as error:
            raise_invalid(error)
        scan = DataScanHandler().get_scan(scan.id)
        return Response(DataScanSerializer(scan).data)


class DataScanView(APIView):
    permission_classes = (IsAdminUser,)

    @extend_schema(
        parameters=[SCAN_PARAMETER],
        tags=[TAG],
        operation_id="admin_data_scanner_get_scan",
        description="Returns a data scan, if the requesting user is staff.",
        responses={
            200: DataScanSerializer,
            404: get_error_schema(["ERROR_DATA_SCAN_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request, scan_id: int) -> Response:
        scan = DataScanHandler().get_scan(scan_id)
        return Response(DataScanSerializer(scan).data)

    @extend_schema(
        parameters=[SCAN_PARAMETER],
        tags=[TAG],
        operation_id="admin_data_scanner_update_scan",
        description="Updates a data scan that isn't running, if the requesting user "
        "is staff. The results that can't belong to the changed scan are deleted.",
        request=DataScanUpdateSerializer,
        responses={
            200: DataScanSerializer,
            400: get_error_schema(["ERROR_REQUEST_BODY_VALIDATION"]),
            404: get_error_schema(["ERROR_DATA_SCAN_DOES_NOT_EXIST"]),
            409: get_error_schema(["ERROR_DATA_SCAN_ALREADY_RUNNING"]),
        },
    )
    @transaction.atomic
    @map_exceptions(EXCEPTIONS)
    @validate_body(DataScanUpdateSerializer, partial=True, return_validated=True)
    def patch(self, request: Request, data, scan_id: int) -> Response:
        scan = DataScanHandler().get_scan(scan_id)
        try:
            action_type_registry.get_by_type(UpdateDataScanActionType).do(
                request.user, scan, **data
            )
        except DataScanInvalid as error:
            raise_invalid(error)
        return Response(DataScanSerializer(DataScanHandler().get_scan(scan_id)).data)

    @extend_schema(
        parameters=[SCAN_PARAMETER],
        tags=[TAG],
        operation_id="admin_data_scanner_delete_scan",
        description="Deletes a data scan that isn't running, with its results, if "
        "the requesting user is staff.",
        responses={
            204: None,
            404: get_error_schema(["ERROR_DATA_SCAN_DOES_NOT_EXIST"]),
            409: get_error_schema(["ERROR_DATA_SCAN_ALREADY_RUNNING"]),
        },
    )
    @transaction.atomic
    @map_exceptions(EXCEPTIONS)
    def delete(self, request: Request, scan_id: int) -> Response:
        scan = DataScanHandler().get_scan(scan_id)
        action_type_registry.get_by_type(DeleteDataScanActionType).do(
            request.user, scan
        )
        return Response(status=HTTP_204_NO_CONTENT)


class DataScanTriggerView(APIView):
    permission_classes = (IsAdminUser,)

    @extend_schema(
        parameters=[SCAN_PARAMETER],
        tags=[TAG],
        operation_id="admin_data_scanner_trigger_scan",
        description="Starts a run of the data scan in the background, if the "
        "requesting user is staff.",
        responses={
            202: DataScanSerializer,
            404: get_error_schema(["ERROR_DATA_SCAN_DOES_NOT_EXIST"]),
            409: get_error_schema(["ERROR_DATA_SCAN_ALREADY_RUNNING"]),
        },
    )
    @transaction.atomic
    @map_exceptions(EXCEPTIONS)
    def post(self, request: Request, scan_id: int) -> Response:
        handler = DataScanHandler()
        scan = handler.get_scan(scan_id)
        handler.trigger_scan(scan)
        return Response(
            DataScanSerializer(handler.get_scan(scan_id)).data,
            status=HTTP_202_ACCEPTED,
        )


class DataScanResultsView(AdminListingView):
    serializer_class = DataScanResultSerializer
    search_fields = ["matched_value"]
    sort_field_mapping = {
        "first_identified_on": "first_identified_on",
        "last_identified_on": "last_identified_on",
    }
    default_order_by = "-first_identified_on"
    sort_tie_breakers = ("-id",)

    def get_queryset(self, request):
        queryset = DataScanHandler().get_results()
        scan_id = request.GET.get("scan_id")
        if scan_id is not None:
            try:
                queryset = queryset.filter(scan_id=int(scan_id))
            except ValueError:
                queryset = queryset.none()
        return queryset

    @extend_schema(
        tags=[TAG],
        operation_id="admin_data_scanner_list_results",
        description="Lists the results of the data scans, if the requesting user is "
        "staff.",
        **AdminListingView.get_extend_schema_parameters(
            "data scan results",
            DataScanResultSerializer,
            search_fields,
            sort_field_mapping,
            extra_parameters=[
                OpenApiParameter(
                    name="scan_id",
                    location=OpenApiParameter.QUERY,
                    type=OpenApiTypes.INT,
                    description="Only return the results of this data scan.",
                )
            ],
        ),
    )
    def get(self, request):
        return super().get(request)


class DataScanResultView(APIView):
    permission_classes = (IsAdminUser,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="result_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the result.",
            )
        ],
        tags=[TAG],
        operation_id="admin_data_scanner_delete_result",
        description="Resolves a result by deleting it, if the requesting user is "
        "staff.",
        responses={
            204: None,
            404: get_error_schema(["ERROR_DATA_SCAN_RESULT_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(EXCEPTIONS)
    def delete(self, request: Request, result_id: int) -> Response:
        handler = DataScanHandler()
        handler.delete_result(handler.get_result(result_id))
        return Response(status=HTTP_204_NO_CONTENT)


class DataScanResultsExportView(APIView):
    permission_classes = (IsAdminUser,)

    @extend_schema(
        tags=[TAG],
        operation_id="admin_data_scanner_export_results",
        description="Starts the export of the results to a CSV file, if the "
        "requesting user is staff. The job can be followed with the jobs endpoint.",
        responses={
            202: job_type_registry.get(EXPORT_JOB_TYPE).response_serializer_class,
            400: get_error_schema(
                ["ERROR_REQUEST_BODY_VALIDATION", "ERROR_MAX_JOB_COUNT_EXCEEDED"]
            ),
        },
        request=job_type_registry.get(EXPORT_JOB_TYPE).request_serializer_class,
    )
    @transaction.atomic
    @map_exceptions({MaxJobCountExceeded: ERROR_MAX_JOB_COUNT_EXCEEDED})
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


class DataScanWorkspaceStructureView(APIView):
    permission_classes = (IsAdminUser,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="workspace_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The id of the workspace.",
            )
        ],
        tags=[TAG],
        operation_id="admin_data_scanner_workspace_structure",
        description="Returns the databases and tables of the workspace with the "
        "fields that can be the source of a data scan, if the requesting user is "
        "staff.",
        responses={
            200: WorkspaceStructureDatabaseSerializer(many=True),
            404: get_error_schema(["ERROR_GROUP_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request, workspace_id: int) -> Response:
        workspace = CoreHandler().get_workspace(workspace_id)
        structure = DataScanHandler().get_workspace_structure(workspace)
        return Response(WorkspaceStructureDatabaseSerializer(structure, many=True).data)
