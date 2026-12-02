from django.db import transaction

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from baserow.api.decorators import map_exceptions, validate_body
from baserow.api.errors import ERROR_USER_NOT_IN_GROUP
from baserow.api.pagination import PageNumberPagination
from baserow.api.schemas import get_error_schema
from baserow.api.utils import validate_data
from baserow.contrib.access_security.field_permissions.actions import (
    UpdateFieldPermissionsActionType,
)
from baserow.contrib.access_security.field_permissions.exceptions import (
    SubjectNotExist,
    SubjectUnsupported,
)
from baserow.contrib.access_security.field_permissions.handler import (
    FieldPermissionsHandler,
)
from baserow.contrib.access_security.field_permissions.operations import (
    ReadFieldPermissionsOperationType,
)
from baserow.contrib.database.api.fields.errors import ERROR_FIELD_DOES_NOT_EXIST
from baserow.contrib.database.fields.exceptions import FieldDoesNotExist
from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.fields.operations import ReadFieldOperationType
from baserow.core.action.registries import action_type_registry
from baserow.core.exceptions import UserNotInWorkspace
from baserow.core.handler import CoreHandler

from .errors import ERROR_SUBJECT_DOES_NOT_EXIST, ERROR_SUBJECT_TYPE_UNSUPPORTED
from .serializers import (
    FieldPermissionsSerializer,
    SubjectOptionSerializer,
    UpdateFieldPermissionsSerializer,
)

TAG = "Field permissions"

FIELD_PARAMETER = OpenApiParameter(
    name="field_id",
    location=OpenApiParameter.PATH,
    type=OpenApiTypes.INT,
    description="The id of the field.",
)

EXCEPTIONS = {
    FieldDoesNotExist: ERROR_FIELD_DOES_NOT_EXIST,
    UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
    SubjectNotExist: ERROR_SUBJECT_DOES_NOT_EXIST,
    SubjectUnsupported: ERROR_SUBJECT_TYPE_UNSUPPORTED,
}


def _get_field(user, field_id: int):
    field = FieldHandler().get_field(field_id)
    workspace = field.table.database.workspace
    CoreHandler().check_permissions(
        user,
        ReadFieldOperationType.type,
        workspace=workspace,
        context=field,
    )
    return field


class FieldPermissionsView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[FIELD_PARAMETER],
        tags=[TAG],
        operation_id="get_field_permissions",
        description="Returns who can write the values of the field.",
        responses={
            200: FieldPermissionsSerializer,
            400: get_error_schema(["ERROR_USER_NOT_IN_GROUP"]),
            404: get_error_schema(["ERROR_FIELD_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request, field_id: int) -> Response:
        field = _get_field(request.user, field_id)
        result = FieldPermissionsHandler.get_field_permissions(request.user, field)
        return Response(FieldPermissionsSerializer(result).data)

    @extend_schema(
        parameters=[FIELD_PARAMETER],
        tags=[TAG],
        operation_id="update_field_permissions",
        description="Changes who can write the values of the field. Only the "
        "values are restricted, everybody who can see the field can still read it.",
        request=UpdateFieldPermissionsSerializer,
        responses={
            200: FieldPermissionsSerializer,
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_SUBJECT_TYPE_UNSUPPORTED",
                ]
            ),
            404: get_error_schema(
                ["ERROR_FIELD_DOES_NOT_EXIST", "ERROR_SUBJECT_DOES_NOT_EXIST"]
            ),
        },
    )
    @transaction.atomic
    @map_exceptions(EXCEPTIONS)
    @validate_body(UpdateFieldPermissionsSerializer, return_validated=True)
    def patch(self, request: Request, data, field_id: int) -> Response:
        field = _get_field(request.user, field_id)
        result = action_type_registry.get_by_type(UpdateFieldPermissionsActionType).do(
            request.user,
            field,
            data["role"],
            data.get("allow_in_forms", False),
            data.get("subjects"),
        )
        return Response(FieldPermissionsSerializer(result).data)


class FieldPermissionSubjectOptionsView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            FIELD_PARAMETER,
            OpenApiParameter(
                name="search",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
                description="Only return the subjects whose name matches.",
            ),
            OpenApiParameter(
                name="exclude_user_ids",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
                description="Comma separated ids of users to leave out.",
            ),
            OpenApiParameter(
                name="page", location=OpenApiParameter.QUERY, type=OpenApiTypes.INT
            ),
            OpenApiParameter(
                name="size", location=OpenApiParameter.QUERY, type=OpenApiTypes.INT
            ),
        ],
        tags=[TAG],
        operation_id="list_field_permission_subject_options",
        description="Lists the people that can be selected for the custom role.",
        responses={
            200: SubjectOptionSerializer(many=True),
            400: get_error_schema(["ERROR_USER_NOT_IN_GROUP"]),
            404: get_error_schema(["ERROR_FIELD_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request, field_id: int) -> Response:
        field = _get_field(request.user, field_id)
        workspace = field.table.database.workspace
        CoreHandler().check_permissions(
            request.user,
            ReadFieldPermissionsOperationType.type,
            workspace=workspace,
            context=field,
        )
        query = validate_data(
            _OptionsQuerySerializer, request.GET, return_validated=True
        )
        queryset = FieldPermissionsHandler.get_subject_options(
            workspace,
            search=query.get("search", ""),
            exclude_user_ids=query.get("exclude_user_ids"),
        )
        paginator = _OptionsPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            SubjectOptionSerializer(page, many=True).data
        )


class _IdsField(serializers.Field):
    def to_internal_value(self, data):
        try:
            ids = [int(i) for i in str(data).split(",") if i.strip()]
        except ValueError:
            raise serializers.ValidationError("Provide positive integers.")
        if any(i < 1 for i in ids):
            raise serializers.ValidationError("Provide positive integers.")
        return ids


class _OptionsQuerySerializer(serializers.Serializer):
    search = serializers.CharField(required=False, allow_blank=True, default="")
    exclude_user_ids = _IdsField(required=False)


class _OptionsPagination(PageNumberPagination):
    page_size = 20
    max_page_size = 100
