from django.db import transaction

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from itsdangerous import BadData
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from baserow.api.decorators import map_exceptions
from baserow.api.errors import ERROR_USER_NOT_IN_GROUP
from baserow.api.schemas import get_error_schema
from baserow.contrib.database.api.export.errors import (
    ERROR_EXPORT_JOB_DOES_NOT_EXIST,
    ERROR_TABLE_ONLY_EXPORT_UNSUPPORTED,
    ERROR_VIEW_UNSUPPORTED_FOR_EXPORT_TYPE,
)
from baserow.contrib.database.api.export.serializers import ExportJobSerializer
from baserow.contrib.database.api.export.views import (
    CreateExportJobSerializer,
    _validate_options,
)
from baserow.contrib.database.api.fields.errors import (
    ERROR_FILTER_FIELD_NOT_FOUND,
    ERROR_ORDER_BY_FIELD_NOT_FOUND,
    ERROR_ORDER_BY_FIELD_NOT_POSSIBLE,
)
from baserow.contrib.database.api.views.errors import (
    ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW,
    ERROR_VIEW_DOES_NOT_EXIST,
    ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST,
    ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD,
    ERROR_VIEW_GROUP_BY_FIELD_NOT_SUPPORTED,
)
from baserow.contrib.database.api.views.utils import (
    get_public_view_authorization_token,
)
from baserow.contrib.database.export.exceptions import (
    ExportJobDoesNotExistException,
    TableOnlyExportUnsupported,
    ViewUnsupportedForExporterType,
)
from baserow.contrib.database.export.handler import ExportHandler
from baserow.contrib.database.export.models import ExportJob
from baserow.contrib.database.export.utils import view_is_publicly_exportable
from baserow.contrib.database.fields.exceptions import (
    FilterFieldNotFound,
    OrderByFieldNotFound,
    OrderByFieldNotPossible,
)
from baserow.contrib.database.views.exceptions import (
    NoAuthorizationToPubliclySharedView,
    ViewDoesNotExist,
    ViewFilterTypeDoesNotExist,
    ViewFilterTypeNotAllowedForField,
    ViewGroupByFieldNotSupported,
)
from baserow.contrib.database.views.handler import ViewHandler
from baserow.core.exceptions import UserNotInWorkspace

from ..signers import export_job_id_to_token, token_to_export_job_id
from .errors import ERROR_PUBLIC_VIEW_EXPORT_NOT_ALLOWED
from .exceptions import PublicViewExportNotAllowed


def _serialize_job_with_signed_id(job: ExportJob) -> dict:
    data = dict(ExportJobSerializer(job).data)
    data["id"] = export_job_id_to_token(job.id)
    return data


class ExportPublicViewView(APIView):
    permission_classes = (AllowAny,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="slug",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.STR,
                description="The slug of the publicly shared view to export.",
            )
        ],
        tags=["Database table export"],
        operation_id="export_publicly_shared_view",
        description=(
            "Creates and starts a new export job for a publicly shared grid view "
            "that has public exporting enabled. The returned job id is a signed "
            "token that must be used with the get public view export endpoint."
        ),
        request=CreateExportJobSerializer,
        responses={
            200: ExportJobSerializer,
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_TABLE_ONLY_EXPORT_UNSUPPORTED",
                    "ERROR_VIEW_UNSUPPORTED_FOR_EXPORT_TYPE",
                    "ERROR_FILTER_FIELD_NOT_FOUND",
                    "ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST",
                    "ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD",
                    "ERROR_ORDER_BY_FIELD_NOT_FOUND",
                    "ERROR_ORDER_BY_FIELD_NOT_POSSIBLE",
                    "ERROR_VIEW_GROUP_BY_FIELD_NOT_SUPPORTED",
                ]
            ),
            401: get_error_schema(["ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW"]),
            403: get_error_schema(["ERROR_PUBLIC_VIEW_EXPORT_NOT_ALLOWED"]),
            404: get_error_schema(["ERROR_VIEW_DOES_NOT_EXIST"]),
        },
    )
    @transaction.atomic
    @map_exceptions(
        {
            UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
            ViewDoesNotExist: ERROR_VIEW_DOES_NOT_EXIST,
            NoAuthorizationToPubliclySharedView: ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW,
            PublicViewExportNotAllowed: ERROR_PUBLIC_VIEW_EXPORT_NOT_ALLOWED,
            TableOnlyExportUnsupported: ERROR_TABLE_ONLY_EXPORT_UNSUPPORTED,
            ViewUnsupportedForExporterType: ERROR_VIEW_UNSUPPORTED_FOR_EXPORT_TYPE,
            FilterFieldNotFound: ERROR_FILTER_FIELD_NOT_FOUND,
            ViewFilterTypeDoesNotExist: ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST,
            ViewFilterTypeNotAllowedForField: ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD,
            OrderByFieldNotFound: ERROR_ORDER_BY_FIELD_NOT_FOUND,
            OrderByFieldNotPossible: ERROR_ORDER_BY_FIELD_NOT_POSSIBLE,
            ViewGroupByFieldNotSupported: ERROR_VIEW_GROUP_BY_FIELD_NOT_SUPPORTED,
        }
    )
    def post(self, request, slug):
        view = ViewHandler().get_public_view_by_slug(
            request.user,
            slug,
            authorization_token=get_public_view_authorization_token(request),
        )
        if not view.public:
            # A member of the workspace can look up a not shared view by slug, but
            # that doesn't make it exportable without permission checks.
            raise ViewDoesNotExist()
        if not view_is_publicly_exportable(None, view):
            raise PublicViewExportNotAllowed()

        option_data = _validate_options(request.data)
        # The view is decided by the slug, never by the request body.
        option_data.pop("view_id", None)

        # Anonymous jobs have no user, the signed id is the only way to find them.
        # Sign the job with the view the request was authorized with, so a later
        # password or slug change stops it.
        public_view_token = ViewHandler().encode_public_view_token(view)
        job = ExportHandler.create_and_start_new_job(
            None,
            view.table,
            view,
            option_data,
            public_view_token=public_view_token,
        )
        return Response(_serialize_job_with_signed_id(job))


class GetPublicViewExportView(APIView):
    permission_classes = (AllowAny,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="job_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.STR,
                description="The signed job id returned when the export was created.",
            )
        ],
        tags=["Database table export"],
        operation_id="get_public_view_export",
        description=(
            "Returns the progress, state and file url of an export job that was "
            "started on a publicly shared view."
        ),
        request=None,
        responses={
            200: ExportJobSerializer,
            404: get_error_schema(["ERROR_EXPORT_JOB_DOES_NOT_EXIST"]),
        },
    )
    @transaction.atomic
    @map_exceptions({ExportJobDoesNotExistException: ERROR_EXPORT_JOB_DOES_NOT_EXIST})
    def get(self, request, job_id):
        try:
            job_pk = token_to_export_job_id(job_id)
        except BadData:
            raise ExportJobDoesNotExistException()

        # Only jobs of anonymous exports are reachable through the signed id.
        job = ExportJob.objects.filter(id=job_pk, user__isnull=True).first()
        if job is None:
            raise ExportJobDoesNotExistException()
        return Response(_serialize_job_with_signed_id(job))
