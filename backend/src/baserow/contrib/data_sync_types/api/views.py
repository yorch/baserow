from django.db import transaction

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from baserow.api.decorators import map_exceptions, validate_body
from baserow.api.errors import ERROR_USER_NOT_IN_GROUP
from baserow.api.schemas import get_error_schema
from baserow.contrib.database.api.data_sync.errors import (
    ERROR_DATA_SYNC_DOES_NOT_EXIST,
)
from baserow.contrib.database.data_sync.exceptions import DataSyncDoesNotExist
from baserow.contrib.database.data_sync.handler import DataSyncHandler
from baserow.contrib.database.data_sync.models import DataSync
from baserow.core.action.registries import action_type_registry
from baserow.core.exceptions import UserNotInWorkspace

from ..actions import UpdatePeriodicDataSyncIntervalActionType
from ..constants import DATA_SYNC_INTERVAL_MANUAL
from ..handler import EnterpriseDataSyncHandler
from .serializers import PeriodicDataSyncIntervalSerializer

DATA_SYNC_ID_PARAMETER = OpenApiParameter(
    name="data_sync_id",
    location=OpenApiParameter.PATH,
    type=OpenApiTypes.INT,
    description="The id of the data sync.",
)


class PeriodicDataSyncIntervalView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[DATA_SYNC_ID_PARAMETER],
        tags=["Database tables"],
        operation_id="get_periodic_data_sync_interval",
        description=(
            "Responds with the periodic data sync interval, if the user has the "
            "right permissions. If it was never configured, then the `MANUAL` "
            "interval is returned."
        ),
        responses={
            200: PeriodicDataSyncIntervalSerializer,
            400: get_error_schema(["ERROR_USER_NOT_IN_GROUP"]),
            404: get_error_schema(["ERROR_DATA_SYNC_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(
        {
            DataSyncDoesNotExist: ERROR_DATA_SYNC_DOES_NOT_EXIST,
            UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
        }
    )
    def get(self, request, data_sync_id):
        periodic_interval = EnterpriseDataSyncHandler().get_periodic_data_sync_interval(
            request.user, data_sync_id
        )
        if periodic_interval is None:
            return Response(
                {
                    "interval": DATA_SYNC_INTERVAL_MANUAL,
                    "when": None,
                    "automatically_deactivated": False,
                }
            )
        return Response(PeriodicDataSyncIntervalSerializer(periodic_interval).data)

    @extend_schema(
        parameters=[DATA_SYNC_ID_PARAMETER],
        tags=["Database tables"],
        operation_id="update_periodic_data_sync_interval",
        description=(
            "Updates the periodic data sync interval, if the user has the right "
            "permissions. Saving it activates the periodic sync again if it was "
            "deactivated. The syncs are executed on behalf of the user making this "
            "request."
        ),
        request=PeriodicDataSyncIntervalSerializer,
        responses={
            200: PeriodicDataSyncIntervalSerializer,
            400: get_error_schema(
                ["ERROR_USER_NOT_IN_GROUP", "ERROR_REQUEST_BODY_VALIDATION"]
            ),
            404: get_error_schema(["ERROR_DATA_SYNC_DOES_NOT_EXIST"]),
        },
    )
    @transaction.atomic
    @map_exceptions(
        {
            DataSyncDoesNotExist: ERROR_DATA_SYNC_DOES_NOT_EXIST,
            UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
        }
    )
    @validate_body(PeriodicDataSyncIntervalSerializer, return_validated=True)
    def patch(self, request, data, data_sync_id):
        data_sync = DataSyncHandler().get_data_sync(
            data_sync_id,
            base_queryset=DataSync.objects.select_for_update(of=("self",)),
        )
        periodic_interval = action_type_registry.get_by_type(
            UpdatePeriodicDataSyncIntervalActionType
        ).do(request.user, data_sync, data["interval"], data.get("when"))
        return Response(PeriodicDataSyncIntervalSerializer(periodic_interval).data)
