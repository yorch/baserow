from django.db import transaction

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.request import Request

from baserow.api.decorators import (
    allowed_includes,
    map_exceptions,
    validate_query_parameters,
)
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
    ERROR_INCOMPATIBLE_FIELD,
    ERROR_ORDER_BY_FIELD_NOT_FOUND,
    ERROR_ORDER_BY_FIELD_NOT_POSSIBLE,
)
from baserow.contrib.database.api.utils import get_include_exclude_field_ids
from baserow.contrib.database.api.views.utils import (
    paginate_and_serialize_queryset,
)
from baserow.contrib.database.fields.exceptions import (
    IncompatibleField,
    OrderByFieldNotFound,
    OrderByFieldNotPossible,
)
from baserow.contrib.database.views.exceptions import (
    ViewDoesNotExist,
)

from ..exceptions import TimelineViewHasInvalidDateSettings
from ..models import TimelineView
from ..utils import raise_if_invalid_timeline_date_settings
from .common import (
    SHARED_LISTING_EXCEPTIONS,
    ExtraViewRowsView,
    PublicExtraViewRowsView,
    include_parameter,
    slug_parameter,
    view_id_parameter,
)
from .errors import (
    ERROR_TIMELINE_DOES_NOT_EXIST,
    ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS,
)

_EXCEPTIONS = {
    **SHARED_LISTING_EXCEPTIONS,
    ViewDoesNotExist: ERROR_TIMELINE_DOES_NOT_EXIST,
    TimelineViewHasInvalidDateSettings: (ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS),
    IncompatibleField: ERROR_INCOMPATIBLE_FIELD,
    OrderByFieldNotFound: ERROR_ORDER_BY_FIELD_NOT_FOUND,
    OrderByFieldNotPossible: ERROR_ORDER_BY_FIELD_NOT_POSSIBLE,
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


class TimelineViewView(ExtraViewRowsView):
    view_model = TimelineView
    select_related = ("start_date_field", "end_date_field")
    prefetch_related = ("viewsort_set",)
    accepts_order_by = True

    def check_view(self, view):
        raise_if_invalid_timeline_date_settings(view)

    def build_payload(
        self, request, view, model, queryset, hidden_field_ids, query_params
    ):
        if ONLY_COUNT_API_PARAM.name in request.GET:
            return {"count": queryset.count()}, None

        field_ids = get_include_exclude_field_ids(
            view.table,
            request.GET.get("include_fields"),
            request.GET.get("exclude_fields"),
        )
        response, page, _ = paginate_and_serialize_queryset(
            queryset, request, field_ids, exclude_field_ids=hidden_field_ids
        )
        return response.data, page

    @extend_schema(
        parameters=[
            view_id_parameter(),
            include_parameter("field_options", "row_metadata"),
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
        return self.list_rows(
            request, view_id, field_options, row_metadata, query_params
        )


class PublicTimelineViewRowsView(PublicExtraViewRowsView):
    view_model = TimelineView
    applies_saved_sorts = True

    def check_view(self, view):
        raise_if_invalid_timeline_date_settings(view)

    def get_queryset_options(self, request, query_params):
        return {
            "search": query_params.get("search"),
            "search_mode": query_params.get("search_mode"),
            "order_by": request.GET.get("order_by"),
            "group_by": request.GET.get("group_by"),
            "include_fields": request.GET.get("include_fields"),
            "exclude_fields": request.GET.get("exclude_fields"),
        }

    def build_payload(self, request, view, model, queryset, field_ids, query_params):
        if ONLY_COUNT_API_PARAM.name in request.GET:
            return {"count": queryset.count()}
        response, _, _ = paginate_and_serialize_queryset(queryset, request, field_ids)
        return response.data

    @extend_schema(
        parameters=[
            slug_parameter(),
            include_parameter("field_options"),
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
        return self.list_rows(request, slug, field_options, query_params)
