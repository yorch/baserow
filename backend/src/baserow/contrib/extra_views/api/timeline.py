from django.db import transaction

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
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
    EXCLUDE_COUNT_API_PARAM,
    LIMIT_LINKED_ITEMS_API_PARAM,
    ONLY_COUNT_API_PARAM,
    SEARCH_MODE_API_PARAM,
)
from baserow.contrib.database.api.fields.errors import (
    ERROR_FIELD_DOES_NOT_EXIST,
    ERROR_FILTER_FIELD_NOT_FOUND,
    ERROR_INCOMPATIBLE_FIELD,
    ERROR_ORDER_BY_FIELD_NOT_FOUND,
    ERROR_ORDER_BY_FIELD_NOT_POSSIBLE,
)
from baserow.contrib.database.api.utils import get_include_exclude_field_ids
from baserow.contrib.database.api.views.errors import (
    ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW,
    ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST,
    ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD,
)
from baserow.contrib.database.api.views.utils import (
    get_hidden_field_ids_for_view_user,
    get_public_view_authorization_token,
    get_public_view_filtered_queryset,
    get_view_filtered_queryset,
    paginate_and_serialize_queryset,
    serialize_rows_metadata,
    serialize_view_field_options,
)
from baserow.contrib.database.fields.exceptions import (
    FieldDoesNotExist,
    FilterFieldNotFound,
    IncompatibleField,
    OrderByFieldNotFound,
    OrderByFieldNotPossible,
)
from baserow.contrib.database.table.operations import ListRowsDatabaseTableOperationType
from baserow.contrib.database.views.exceptions import (
    NoAuthorizationToPubliclySharedView,
    ViewDoesNotExist,
    ViewFilterTypeDoesNotExist,
    ViewFilterTypeNotAllowedForField,
)
from baserow.contrib.database.views.filters import AdHocFilters
from baserow.contrib.database.views.handler import ViewHandler
from baserow.contrib.database.views.operations import ListViewRowsOperationType
from baserow.contrib.database.views.signals import view_loaded
from baserow.contrib.database.views.utils import check_permissions_with_view_fallback
from baserow.core.exceptions import UserNotInWorkspace

from ..exceptions import TimelineViewHasInvalidDateSettings
from ..models import TimelineView
from ..utils import raise_if_invalid_timeline_date_settings
from .common import apply_default_public_sorts
from .errors import (
    ERROR_TIMELINE_DOES_NOT_EXIST,
    ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS,
)

_EXCEPTIONS = {
    UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
    ViewDoesNotExist: ERROR_TIMELINE_DOES_NOT_EXIST,
    TimelineViewHasInvalidDateSettings: (
        ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS
    ),
    IncompatibleField: ERROR_INCOMPATIBLE_FIELD,
    FilterFieldNotFound: ERROR_FILTER_FIELD_NOT_FOUND,
    ViewFilterTypeDoesNotExist: ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST,
    ViewFilterTypeNotAllowedForField: ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD,
    OrderByFieldNotFound: ERROR_ORDER_BY_FIELD_NOT_FOUND,
    OrderByFieldNotPossible: ERROR_ORDER_BY_FIELD_NOT_POSSIBLE,
    FieldDoesNotExist: ERROR_FIELD_DOES_NOT_EXIST,
    NoAuthorizationToPubliclySharedView: ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW,
}

_COMMON_PARAMETERS = [
    OpenApiParameter(
        name="limit",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.INT,
        description="Defines how many rows should be returned.",
    ),
    OpenApiParameter(
        name="offset",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.INT,
        description="Can only be used in combination with `limit`.",
    ),
    OpenApiParameter(
        name="page",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.INT,
        description="Defines which page of rows should be returned.",
    ),
    OpenApiParameter(
        name="size",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.INT,
        description="Can only be used in combination with `page`.",
    ),
    OpenApiParameter(
        name="search",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.STR,
        description="Only rows matching the search are returned.",
    ),
    OpenApiParameter(
        name="order_by",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.STR,
        description="Orders by the provided field ids separated by comma. Prepend "
        "`-` for descending order.",
    ),
    OpenApiParameter(
        name="include_fields",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.STR,
        description="Only the listed fields (`field_1,field_2`) are returned.",
    ),
    OpenApiParameter(
        name="exclude_fields",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.STR,
        description="The listed fields (`field_1,field_2`) are left out.",
    ),
    ONLY_COUNT_API_PARAM,
    EXCLUDE_COUNT_API_PARAM,
    SEARCH_MODE_API_PARAM,
    LIMIT_LINKED_ITEMS_API_PARAM,
]


class TimelineViewView(APIView):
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
            *_COMMON_PARAMETERS,
            *ADHOC_FILTERS_API_PARAMS_NO_COMBINE,
        ],
        tags=["Database table timeline view"],
        operation_id="list_database_table_timeline_view_rows",
        description="Lists the rows of the table of the timeline view. The "
        "response is paginated.",
        responses={
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS",
                    "ERROR_INCOMPATIBLE_FIELD",
                    "ERROR_PAGE_SIZE_LIMIT",
                ]
            ),
            404: get_error_schema(["ERROR_TIMELINE_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(_EXCEPTIONS)
    @allowed_includes("field_options", "row_metadata")
    @validate_query_parameters(SearchQueryParamSerializer, return_validated=True)
    def get(
        self,
        request: Request,
        view_id: int,
        field_options: bool,
        row_metadata: bool,
        query_params,
    ):
        include_fields = request.GET.get("include_fields")
        exclude_fields = request.GET.get("exclude_fields")
        adhoc_filters = AdHocFilters.from_request(request)
        order_by = request.GET.get("order_by")

        view = ViewHandler().get_view_as_user(
            request.user,
            view_id,
            TimelineView,
            base_queryset=TimelineView.objects.select_related(
                "start_date_field", "end_date_field"
            ).prefetch_related("viewsort_set"),
        )
        check_permissions_with_view_fallback(
            ListRowsDatabaseTableOperationType.type,
            ListViewRowsOperationType.type,
            request.user,
            view.table,
            view,
        )
        raise_if_invalid_timeline_date_settings(view)

        field_ids = get_include_exclude_field_ids(
            view.table, include_fields, exclude_fields
        )
        hidden_field_ids = get_hidden_field_ids_for_view_user(request.user, view)
        queryset = get_view_filtered_queryset(
            request.user,
            view,
            adhoc_filters,
            order_by,
            query_params,
            hidden_field_ids=hidden_field_ids,
        )
        model = queryset.model

        if ONLY_COUNT_API_PARAM.name in request.GET:
            return Response({"count": queryset.count()})

        response, page, _ = paginate_and_serialize_queryset(
            queryset, request, field_ids, exclude_field_ids=hidden_field_ids
        )
        if field_options:
            response.data.update(
                **serialize_view_field_options(
                    view, model, exclude_field_ids=hidden_field_ids
                )
            )
        if row_metadata:
            response.data.update(
                row_metadata=serialize_rows_metadata(request.user, view, page)
            )

        view_loaded.send(
            sender=self,
            table=view.table,
            view=view,
            table_model=model,
            user=request.user,
        )
        return response


class PublicTimelineViewRowsView(APIView):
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
            *_COMMON_PARAMETERS,
            *ADHOC_FILTERS_API_PARAMS,
        ],
        tags=["Database table timeline view"],
        operation_id="public_list_database_table_timeline_view_rows",
        description="Lists the rows of the publicly shared timeline view.",
        responses={
            400: get_error_schema(
                [
                    "ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS",
                    "ERROR_INCOMPATIBLE_FIELD",
                    "ERROR_PAGE_SIZE_LIMIT",
                ]
            ),
            401: get_error_schema(["ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW"]),
            404: get_error_schema(["ERROR_TIMELINE_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(_EXCEPTIONS)
    @transaction.atomic
    @allowed_includes("field_options")
    @validate_query_parameters(SearchQueryParamSerializer, return_validated=True)
    def get(self, request: Request, slug: str, field_options: bool, query_params):
        view = ViewHandler().get_public_view_by_slug(
            request.user,
            slug,
            TimelineView,
            authorization_token=get_public_view_authorization_token(request),
        )
        raise_if_invalid_timeline_date_settings(view)

        (
            queryset,
            field_ids,
            publicly_visible_field_options,
        ) = get_public_view_filtered_queryset(view, request, query_params)
        model = queryset.model
        if request.GET.get("order_by") is None:
            queryset = apply_default_public_sorts(
                view, queryset, publicly_visible_field_options
            )

        if ONLY_COUNT_API_PARAM.name in request.GET:
            return Response({"count": queryset.count()})

        response, _, _ = paginate_and_serialize_queryset(queryset, request, field_ids)
        if field_options:
            context = {"field_options": publicly_visible_field_options}
            response.data.update(
                **serialize_view_field_options(
                    view, model, create_if_missing=False, context=context
                )
            )
        return response
