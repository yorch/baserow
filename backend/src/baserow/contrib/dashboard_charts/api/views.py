from typing import Any, Dict

from django.db import transaction

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from baserow.api.applications.serializers import (
    PolymorphicApplicationResponseSerializer,
)
from baserow.api.decorators import map_exceptions, validate_body
from baserow.api.errors import ERROR_USER_NOT_IN_GROUP
from baserow.api.schemas import (
    CLIENT_SESSION_ID_SCHEMA_PARAMETER,
    CLIENT_UNDO_REDO_ACTION_GROUP_ID_SCHEMA_PARAMETER,
    get_error_schema,
)
from baserow.contrib.dashboard.actions import UpdateDashboardSharingActionType
from baserow.contrib.dashboard.api.errors import ERROR_DASHBOARD_DOES_NOT_EXIST
from baserow.contrib.dashboard.exceptions import DashboardDoesNotExist
from baserow.contrib.dashboard.handler import DashboardHandler
from baserow.core.action.registries import action_type_registry
from baserow.core.exceptions import UserNotInWorkspace
from baserow.core.handler import CoreHandler
from baserow.core.operations import UpdateApplicationOperationType

from ..exceptions import CannotUpdatePremiumAttributesOnTemplate
from .errors import ERROR_CANNOT_UPDATE_PREMIUM_ATTRIBUTES_ON_TEMPLATE
from .serializers import UpdatePremiumDashboardAttributesSerializer


class PremiumDashboardAttributesView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="dashboard_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                required=True,
                description="Updates the attributes of the dashboard related to "
                "the provided value.",
            ),
            CLIENT_SESSION_ID_SCHEMA_PARAMETER,
            CLIENT_UNDO_REDO_ACTION_GROUP_ID_SCHEMA_PARAMETER,
        ],
        tags=["Dashboard"],
        operation_id="update_premium_dashboard_attributes",
        description=(
            "Changes whether the Baserow logo is shown on the publicly shared "
            "dashboard and on its password page."
        ),
        request=UpdatePremiumDashboardAttributesSerializer,
        responses={
            200: PolymorphicApplicationResponseSerializer,
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_CANNOT_UPDATE_PREMIUM_ATTRIBUTES_ON_TEMPLATE",
                ]
            ),
            404: get_error_schema(["ERROR_DASHBOARD_DOES_NOT_EXIST"]),
        },
    )
    @transaction.atomic
    @map_exceptions(
        {
            UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
            DashboardDoesNotExist: ERROR_DASHBOARD_DOES_NOT_EXIST,
            CannotUpdatePremiumAttributesOnTemplate: ERROR_CANNOT_UPDATE_PREMIUM_ATTRIBUTES_ON_TEMPLATE,
        }
    )
    @validate_body(UpdatePremiumDashboardAttributesSerializer, return_validated=True)
    def patch(
        self, request: Request, dashboard_id: int, data: Dict[str, Any]
    ) -> Response:
        dashboard = DashboardHandler().get_dashboard(dashboard_id)
        CoreHandler().check_permissions(
            request.user,
            UpdateApplicationOperationType.type,
            workspace=dashboard.workspace,
            context=dashboard,
        )
        if dashboard.workspace.has_template():
            raise CannotUpdatePremiumAttributesOnTemplate()

        dashboard = action_type_registry.get_by_type(
            UpdateDashboardSharingActionType
        ).do(request.user, dashboard_id, **data)
        return Response(PolymorphicApplicationResponseSerializer(dashboard).data)
