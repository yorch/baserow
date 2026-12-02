from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.http import HttpResponse

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from baserow.api.decorators import (
    allowed_includes,
    map_exceptions,
    validate_query_parameters,
)
from baserow.api.errors import ERROR_USER_NOT_IN_GROUP
from baserow.api.schemas import get_error_schema
from baserow.api.search.serializers import SearchQueryParamSerializer
from baserow.contrib.database.api.constants import (
    ADHOC_FILTERS_API_PARAMS,
    ADHOC_FILTERS_API_PARAMS_NO_COMBINE,
    LIMIT_LINKED_ITEMS_API_PARAM,
    SEARCH_MODE_API_PARAM,
)
from baserow.contrib.database.api.fields.errors import (
    ERROR_FIELD_DOES_NOT_EXIST,
    ERROR_FILTER_FIELD_NOT_FOUND,
)
from baserow.contrib.database.api.views.errors import (
    ERROR_CANNOT_SHARE_VIEW_TYPE,
    ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW,
    ERROR_VIEW_DOES_NOT_EXIST,
    ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST,
    ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD,
)
from baserow.contrib.database.api.views.serializers import ViewSerializer
from baserow.contrib.database.api.views.utils import (
    get_hidden_field_ids_for_view_user,
    get_public_view_authorization_token,
    get_view_filtered_queryset,
    serialize_rows_metadata,
    serialize_view_field_options,
)
from baserow.contrib.database.fields.exceptions import (
    FieldDoesNotExist,
    FilterFieldNotFound,
)
from baserow.contrib.database.table.operations import ListRowsDatabaseTableOperationType
from baserow.contrib.database.views.exceptions import (
    CannotShareViewTypeError,
    NoAuthorizationToPubliclySharedView,
    ViewDoesNotExist,
    ViewFilterTypeDoesNotExist,
    ViewFilterTypeNotAllowedForField,
)
from baserow.contrib.database.views.filters import AdHocFilters
from baserow.contrib.database.views.handler import ViewHandler
from baserow.contrib.database.views.operations import ListViewRowsOperationType
from baserow.contrib.database.views.registries import view_type_registry
from baserow.contrib.database.views.signals import view_loaded
from baserow.contrib.database.views.utils import check_permissions_with_view_fallback
from baserow.core.action.registries import action_type_registry
from baserow.core.exceptions import UserNotInWorkspace

from ..actions import RotateCalendarIcalSlugActionType
from ..constants import (
    CALENDAR_DEFAULT_DAY_LIMIT,
    CALENDAR_MAX_DAY_LIMIT,
    MAX_NUMBER_CALENDAR_DAYS,
)
from ..exceptions import CalendarViewHasNoDateField
from ..handler import CalendarHandler
from ..ical_utils import build_calendar
from ..models import CalendarView
from .common import all_rows, serialize_grouped_rows
from .errors import ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD


def validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise serializers.ValidationError("The provided timezone is not valid.")
    return value


class CalendarRowsQuerySerializer(SearchQueryParamSerializer):
    from_timestamp = serializers.DateTimeField()
    to_timestamp = serializers.DateTimeField()
    limit = serializers.IntegerField(
        required=False,
        default=CALENDAR_DEFAULT_DAY_LIMIT,
        min_value=1,
        max_value=CALENDAR_MAX_DAY_LIMIT,
    )
    offset = serializers.IntegerField(required=False, default=0, min_value=0)
    user_timezone = serializers.CharField(
        required=False, default="UTC", validators=[validate_timezone]
    )

    def validate(self, attrs):
        from_timestamp = attrs["from_timestamp"]
        to_timestamp = attrs["to_timestamp"]
        if from_timestamp > to_timestamp:
            raise serializers.ValidationError(
                "from_timestamp must be before or equal to to_timestamp."
            )
        if (to_timestamp - from_timestamp).days > MAX_NUMBER_CALENDAR_DAYS:
            raise serializers.ValidationError(
                "the number of days between from_timestamp and to_timestamp must be "
                f"less than {MAX_NUMBER_CALENDAR_DAYS} days"
            )
        return attrs


_PARAMETERS = [
    OpenApiParameter(
        name="from_timestamp",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.DATETIME,
        required=True,
        description="The start of the requested range (inclusive).",
    ),
    OpenApiParameter(
        name="to_timestamp",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.DATETIME,
        required=True,
        description="The end of the requested range. At most "
        f"{MAX_NUMBER_CALENDAR_DAYS} days after `from_timestamp`.",
    ),
    OpenApiParameter(
        name="limit",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.INT,
        description="The maximum number of rows returned per day.",
    ),
    OpenApiParameter(
        name="offset",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.INT,
        description="The offset applied to the rows of every day.",
    ),
    OpenApiParameter(
        name="user_timezone",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.STR,
        description="IANA timezone used to split days when the date field includes "
        "time without a forced timezone.",
    ),
    LIMIT_LINKED_ITEMS_API_PARAM,
]

_EXCEPTIONS = {
    UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
    ViewDoesNotExist: ERROR_VIEW_DOES_NOT_EXIST,
    CalendarViewHasNoDateField: ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD,
    FilterFieldNotFound: ERROR_FILTER_FIELD_NOT_FOUND,
    ViewFilterTypeDoesNotExist: ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST,
    ViewFilterTypeNotAllowedForField: ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD,
    FieldDoesNotExist: ERROR_FIELD_DOES_NOT_EXIST,
    NoAuthorizationToPubliclySharedView: ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW,
}


class CalendarViewView(APIView):
    permission_classes = (AllowAny,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="view_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="Returns only rows that belong to the related view's "
                "table.",
            ),
            OpenApiParameter(
                name="include",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
                description="A comma separated list allowing the values of "
                "`field_options` and `row_metadata`.",
            ),
            OpenApiParameter(
                name="search",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
                description="Only rows matching the search are returned.",
            ),
            SEARCH_MODE_API_PARAM,
            *_PARAMETERS,
            *ADHOC_FILTERS_API_PARAMS_NO_COMBINE,
        ],
        tags=["Database table calendar view"],
        operation_id="list_database_table_calendar_view_rows",
        description="Lists the rows of the table grouped by the day of the date "
        "field of the calendar view.",
        responses={
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD",
                    "ERROR_QUERY_PARAMETER_VALIDATION",
                    "ERROR_FILTER_FIELD_NOT_FOUND",
                    "ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST",
                    "ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD",
                    "ERROR_FILTERS_PARAM_VALIDATION_ERROR",
                ]
            ),
            404: get_error_schema(["ERROR_VIEW_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(_EXCEPTIONS)
    @allowed_includes("field_options", "row_metadata")
    @validate_query_parameters(CalendarRowsQuerySerializer, return_validated=True)
    def get(
        self,
        request: Request,
        view_id: int,
        field_options: bool,
        row_metadata: bool,
        query_params,
    ):
        adhoc_filters = AdHocFilters.from_request(request)
        view = ViewHandler().get_view_as_user(
            request.user,
            view_id,
            CalendarView,
            base_queryset=CalendarView.objects.select_related("date_field"),
        )
        check_permissions_with_view_fallback(
            ListRowsDatabaseTableOperationType.type,
            ListViewRowsOperationType.type,
            request.user,
            view.table,
            view,
        )

        model = view.table.get_model()
        hidden_field_ids = get_hidden_field_ids_for_view_user(request.user, view)
        queryset = get_view_filtered_queryset(
            request.user,
            view,
            adhoc_filters,
            None,
            query_params,
            model=model,
            hidden_field_ids=hidden_field_ids,
        )
        grouped = CalendarHandler.get_rows_grouped_by_date_field(
            view.date_field,
            queryset,
            query_params["from_timestamp"],
            query_params["to_timestamp"],
            query_params["limit"],
            query_params["offset"],
            query_params["user_timezone"],
        )

        response = {
            "rows": serialize_grouped_rows(
                request, model, grouped, exclude_field_ids=hidden_field_ids
            )
        }
        if field_options:
            response.update(
                serialize_view_field_options(
                    view, model, exclude_field_ids=hidden_field_ids
                )
            )
        if row_metadata:
            response["row_metadata"] = serialize_rows_metadata(
                request.user, view, all_rows(grouped)
            )

        view_loaded.send(
            sender=self,
            table=view.table,
            view=view,
            table_model=model,
            user=request.user,
        )
        return Response(response)


class PublicCalendarViewView(APIView):
    permission_classes = (AllowAny,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="slug",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.STR,
                description="Returns only rows that belong to the related view.",
            ),
            OpenApiParameter(
                name="include",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
                description="A comma separated list allowing the value "
                "`field_options`.",
            ),
            *_PARAMETERS,
            *ADHOC_FILTERS_API_PARAMS,
        ],
        tags=["Database table calendar view"],
        operation_id="public_list_database_table_calendar_view_rows",
        description="Lists the rows of the publicly shared calendar view grouped "
        "by day.",
        responses={
            400: get_error_schema(
                [
                    "ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD",
                    "ERROR_QUERY_PARAMETER_VALIDATION",
                ]
            ),
            401: get_error_schema(["ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW"]),
            404: get_error_schema(["ERROR_VIEW_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(_EXCEPTIONS)
    @transaction.atomic
    @allowed_includes("field_options")
    @validate_query_parameters(CalendarRowsQuerySerializer, return_validated=True)
    def get(self, request: Request, slug: str, field_options: bool, query_params):
        adhoc_filters = AdHocFilters.from_request(request)
        view = ViewHandler().get_public_view_by_slug(
            request.user,
            slug,
            CalendarView,
            authorization_token=get_public_view_authorization_token(request),
        )
        view_type = view_type_registry.get_by_model(view)
        model = view.table.get_model()
        (
            queryset,
            field_ids,
            publicly_visible_field_options,
        ) = ViewHandler().get_public_rows_queryset_and_field_ids(
            view,
            adhoc_filters=adhoc_filters,
            table_model=model,
            view_type=view_type,
        )
        grouped = CalendarHandler.get_rows_grouped_by_date_field(
            view.date_field,
            queryset,
            query_params["from_timestamp"],
            query_params["to_timestamp"],
            query_params["limit"],
            query_params["offset"],
            query_params["user_timezone"],
        )
        response = {
            "rows": serialize_grouped_rows(
                request, model, grouped, field_ids=list(field_ids)
            )
        }
        if field_options:
            context = {"field_options": publicly_visible_field_options}
            response.update(
                serialize_view_field_options(
                    view, model, create_if_missing=False, context=context
                )
            )
        return Response(response)


class CalendarViewICalFeedView(APIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="ical_slug",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.STR,
                description="The secret slug of the iCal feed.",
            ),
        ],
        tags=["Database table calendar view"],
        operation_id="get_database_table_calendar_view_ical_feed",
        description="Returns the rows of the calendar view as an iCal feed that "
        "can be subscribed to by external calendar applications.",
        responses={
            200: OpenApiTypes.STR,
            400: get_error_schema(["ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD"]),
            404: get_error_schema(["ERROR_VIEW_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(
        {
            ViewDoesNotExist: ERROR_VIEW_DOES_NOT_EXIST,
            CalendarViewHasNoDateField: ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD,
        }
    )
    def get(self, request: Request, ical_slug: str):
        view = ViewHandler().get_view(
            ical_slug,
            CalendarView,
            base_queryset=CalendarView.objects.select_related("date_field"),
            pk_field="ical_slug",
        )
        if not view.ical_public:
            raise ViewDoesNotExist()

        queryset = ViewHandler().get_queryset(AnonymousUser(), view)
        limit = settings.BASEROW_ICAL_VIEW_MAX_EVENTS
        calendar = build_calendar(queryset, view, limit=limit)

        response = HttpResponse(calendar.to_ical(), content_type="text/calendar")
        response["Cache-Control"] = "max-age=1800"
        return response


class RotateCalendarIcalSlugView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="view_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="Rotates the iCal slug of the calendar view.",
            )
        ],
        tags=["Database table calendar view"],
        operation_id="rotate_database_view_calendar_ical_slug",
        description="Generates a new unique slug for the iCal feed of the calendar "
        "view. Anyone with the old URL can no longer access the feed.",
        request=None,
        responses={
            400: get_error_schema(
                ["ERROR_USER_NOT_IN_GROUP", "ERROR_CANNOT_SHARE_VIEW_TYPE"]
            ),
            404: get_error_schema(["ERROR_VIEW_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(
        {
            UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
            ViewDoesNotExist: ERROR_VIEW_DOES_NOT_EXIST,
            CannotShareViewTypeError: ERROR_CANNOT_SHARE_VIEW_TYPE,
        }
    )
    @transaction.atomic
    def post(self, request: Request, view_id: int) -> Response:
        view = ViewHandler().get_view_for_update(request.user, view_id).specific
        if not isinstance(view, CalendarView):
            raise ViewDoesNotExist()
        view = action_type_registry.get_by_type(RotateCalendarIcalSlugActionType).do(
            request.user, view
        )
        serializer = view_type_registry.get_serializer(
            view, ViewSerializer, context={"user": request.user}
        )
        return Response(serializer.data)
