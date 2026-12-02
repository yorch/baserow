from typing import Any, Dict

from django.db import transaction

from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAdminUser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.status import HTTP_204_NO_CONTENT
from rest_framework.views import APIView

from baserow.api.auth_provider.errors import (
    ERROR_AUTH_PROVIDER_CANNOT_BE_CREATED,
    ERROR_AUTH_PROVIDER_CANNOT_BE_DELETED,
    ERROR_AUTH_PROVIDER_DOES_NOT_EXIST,
    ERROR_CANNOT_DISABLE_ALL_AUTH_PROVIDERS,
)
from baserow.api.auth_provider.serializers import AuthProviderSerializer
from baserow.api.decorators import map_exceptions, validate_body_custom_fields
from baserow.api.schemas import get_error_schema
from baserow.api.utils import validate_data_custom_fields
from baserow.contrib.sso.api.admin.serializers import (
    CreateAuthProviderSerializer,
    NextAuthProviderIdSerializer,
    UpdateAuthProviderSerializer,
)
from baserow.core.auth_provider.exceptions import (
    AuthProviderModelNotFound,
    CannotCreateAuthProvider,
    CannotDeleteAuthProvider,
    CannotDisableLastAuthProvider,
)
from baserow.core.auth_provider.handler import AuthProviderHandler
from baserow.core.auth_provider.models import AuthProviderModel
from baserow.core.registries import auth_provider_type_registry

ADMIN_AUTH_PROVIDER_ERRORS = {
    AuthProviderModelNotFound: ERROR_AUTH_PROVIDER_DOES_NOT_EXIST,
    CannotCreateAuthProvider: ERROR_AUTH_PROVIDER_CANNOT_BE_CREATED,
    CannotDeleteAuthProvider: ERROR_AUTH_PROVIDER_CANNOT_BE_DELETED,
    CannotDisableLastAuthProvider: ERROR_CANNOT_DISABLE_ALL_AUTH_PROVIDERS,
}


def serialize_provider(provider: AuthProviderModel) -> Dict[str, Any]:
    provider = provider.specific
    return provider.get_type().get_serializer(provider, AuthProviderSerializer).data


class AdminAuthProvidersView(APIView):
    permission_classes = (IsAdminUser,)

    @extend_schema(
        tags=["Admin"],
        operation_id="admin_list_auth_providers",
        description=(
            "Lists all the authentication provider types with the providers that are "
            "configured for each of them.\n\nThis is an **enterprise** feature."
        ),
        responses={
            200: None,
            401: None,
            403: get_error_schema(["ERROR_USER_NOT_IN_GROUP"]),
        },
    )
    def get(self, request: Request) -> Response:
        return Response(
            {
                "auth_provider_types": [
                    provider_type.export_serialized()
                    for provider_type in auth_provider_type_registry.get_all()
                ]
            }
        )

    @extend_schema(
        tags=["Admin"],
        operation_id="admin_create_auth_provider",
        description="Creates a new authentication provider.",
        responses={
            200: None,
            400: get_error_schema(
                [
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_AUTH_PROVIDER_CANNOT_BE_CREATED",
                ]
            ),
        },
    )
    @transaction.atomic
    @map_exceptions(ADMIN_AUTH_PROVIDER_ERRORS)
    @validate_body_custom_fields(
        auth_provider_type_registry, base_serializer_class=CreateAuthProviderSerializer
    )
    def post(self, request: Request, data: Dict[str, Any]) -> Response:
        provider_type = auth_provider_type_registry.get(data.pop("type"))
        with provider_type.map_api_exceptions():
            provider = AuthProviderHandler.create_auth_provider(
                request.user, provider_type, **data
            )
        return Response(serialize_provider(provider))


class AdminAuthProviderView(APIView):
    permission_classes = (IsAdminUser,)

    @extend_schema(
        tags=["Admin"],
        operation_id="admin_get_auth_provider",
        description="Returns the requested authentication provider.",
        responses={
            200: None,
            404: get_error_schema(["ERROR_AUTH_PROVIDER_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(ADMIN_AUTH_PROVIDER_ERRORS)
    def get(self, request: Request, auth_provider_id: int) -> Response:
        provider = AuthProviderHandler.get_auth_provider_by_id(auth_provider_id)
        return Response(serialize_provider(provider))

    @extend_schema(
        tags=["Admin"],
        operation_id="admin_update_auth_provider",
        description="Updates the authentication provider.",
        responses={
            200: None,
            400: get_error_schema(
                [
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_CANNOT_DISABLE_ALL_AUTH_PROVIDERS",
                ]
            ),
            404: get_error_schema(["ERROR_AUTH_PROVIDER_DOES_NOT_EXIST"]),
        },
    )
    @transaction.atomic
    @map_exceptions(ADMIN_AUTH_PROVIDER_ERRORS)
    def patch(self, request: Request, auth_provider_id: int) -> Response:
        provider = AuthProviderHandler.get_auth_provider_by_id(auth_provider_id)
        provider_type = provider.get_type()
        data = validate_data_custom_fields(
            provider_type.type,
            auth_provider_type_registry,
            request.data,
            base_serializer_class=UpdateAuthProviderSerializer,
            partial=True,
            return_validated=True,
        )
        with provider_type.map_api_exceptions():
            provider = AuthProviderHandler.update_auth_provider(
                request.user, provider, **data
            )
        return Response(serialize_provider(provider))

    @extend_schema(
        tags=["Admin"],
        operation_id="admin_delete_auth_provider",
        description="Deletes the authentication provider.",
        responses={
            204: None,
            400: get_error_schema(
                [
                    "ERROR_AUTH_PROVIDER_CANNOT_BE_DELETED",
                    "ERROR_CANNOT_DISABLE_ALL_AUTH_PROVIDERS",
                ]
            ),
            404: get_error_schema(["ERROR_AUTH_PROVIDER_DOES_NOT_EXIST"]),
        },
    )
    @transaction.atomic
    @map_exceptions(ADMIN_AUTH_PROVIDER_ERRORS)
    def delete(self, request: Request, auth_provider_id: int) -> Response:
        provider = AuthProviderHandler.get_auth_provider_by_id(auth_provider_id)
        AuthProviderHandler.delete_auth_provider(request.user, provider)
        return Response(status=HTTP_204_NO_CONTENT)


class AdminNextAuthProviderIdView(APIView):
    permission_classes = (IsAdminUser,)

    @extend_schema(exclude=True)
    def get(self, request: Request) -> Response:
        return Response(
            NextAuthProviderIdSerializer(
                {"next_provider_id": AuthProviderModel.get_next_provider_id()}
            ).data
        )
