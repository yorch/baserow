from typing import List, Optional

from django.conf import settings
from django.db import transaction

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.request import Request

from baserow.api.decorators import allowed_includes, map_exceptions
from baserow.api.pagination import raise_page_size_limit_exceeded
from baserow.api.schemas import get_error_schema
from baserow.contrib.database.api.constants import (
    ADHOC_FILTERS_API_PARAMS,
    ADHOC_FILTERS_API_PARAMS_NO_COMBINE,
    LIMIT_LINKED_ITEMS_API_PARAM,
)
from baserow.contrib.database.api.fields.errors import (
    ERROR_ORDER_BY_FIELD_NOT_FOUND,
    ERROR_ORDER_BY_FIELD_NOT_POSSIBLE,
)
from baserow.contrib.database.fields.exceptions import (
    OrderByFieldNotFound,
    OrderByFieldNotPossible,
)
from baserow.contrib.database.views.exceptions import (
    ViewDoesNotExist,
)

from ..constants import KANBAN_DEFAULT_STACK_LIMIT
from ..exceptions import (
    InvalidSelectOptionParameter,
    KanbanViewHasNoSingleSelectField,
)
from ..handler import KanbanHandler, SelectOptionStackSettings
from ..models import KanbanView
from .common import (
    SHARED_LISTING_EXCEPTIONS,
    ExtraViewRowsView,
    PublicExtraViewRowsView,
    all_rows,
    include_parameter,
    serialize_grouped_rows,
    slug_parameter,
    view_id_parameter,
)
from .errors import (
    ERROR_INVALID_SELECT_OPTION_PARAMETER,
    ERROR_KANBAN_DOES_NOT_EXIST,
    ERROR_KANBAN_VIEW_HAS_NO_SINGLE_SELECT_FIELD,
)


def _parse_int(value: Optional[str], default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed >= 0 else default


def _parse_select_option(raw: str, default_limit: int, default_offset: int):
    parts = raw.split(",")
    if len(parts) > 3:
        raise InvalidSelectOptionParameter(raw)
    try:
        option_id = None if parts[0].strip() == "null" else int(parts[0])
        limit = int(parts[1]) if len(parts) > 1 else default_limit
        offset = int(parts[2]) if len(parts) > 2 else default_offset
    except ValueError:
        raise InvalidSelectOptionParameter(raw)
    if limit < 0 or offset < 0 or (option_id is not None and option_id < 0):
        raise InvalidSelectOptionParameter(raw)
    return SelectOptionStackSettings(option_id, limit, offset)


def parse_kanban_paging(request: Request):
    """
    Parses the `limit`, `offset` and `select_option` query parameters.

    :return: tuple of the default limit, default offset and the optional list of
        stack settings (`None` when all stacks are requested).
    :raises InvalidSelectOptionParameter: when a select option is malformed.
    """

    page_size_limit = settings.ROW_PAGE_SIZE_LIMIT
    default_limit = _parse_int(
        request.GET.get("limit"), min(KANBAN_DEFAULT_STACK_LIMIT, page_size_limit)
    )
    default_offset = _parse_int(request.GET.get("offset"), 0)
    if default_limit > page_size_limit:
        raise_page_size_limit_exceeded(page_size_limit)

    raw_options: List[str] = [
        o for o in request.GET.getlist("select_option") if o != ""
    ]
    stack_settings = None
    if raw_options:
        stack_settings = [
            _parse_select_option(raw, default_limit, default_offset)
            for raw in raw_options
        ]
        if any(s.limit > page_size_limit for s in stack_settings):
            raise_page_size_limit_exceeded(page_size_limit)
    return default_limit, default_offset, stack_settings


KANBAN_QUERY_PARAMETERS = [
    OpenApiParameter(
        name="limit",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.INT,
        description="The maximum number of rows returned per stack.",
    ),
    OpenApiParameter(
        name="offset",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.INT,
        description="The offset applied to every stack.",
    ),
    OpenApiParameter(
        name="select_option",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.STR,
        many=True,
        description="Only returns the stack of the provided select option. The "
        "structure is `id,limit,offset` (e.g. `1,2,3`), `null` is the stack of "
        "rows without a value. Can be provided multiple times.",
    ),
    LIMIT_LINKED_ITEMS_API_PARAM,
]

_EXCEPTIONS = {
    **SHARED_LISTING_EXCEPTIONS,
    ViewDoesNotExist: ERROR_KANBAN_DOES_NOT_EXIST,
    KanbanViewHasNoSingleSelectField: ERROR_KANBAN_VIEW_HAS_NO_SINGLE_SELECT_FIELD,
    InvalidSelectOptionParameter: ERROR_INVALID_SELECT_OPTION_PARAMETER,
    OrderByFieldNotFound: ERROR_ORDER_BY_FIELD_NOT_FOUND,
    OrderByFieldNotPossible: ERROR_ORDER_BY_FIELD_NOT_POSSIBLE,
}


def _fetch_stacks(view, queryset, paging):
    default_limit, default_offset, stack_settings = paging
    return KanbanHandler.fetch_rows_per_select_option(
        view.single_select_field,
        queryset,
        default_limit,
        default_offset,
        stack_settings,
    )


class KanbanViewView(ExtraViewRowsView):
    view_model = KanbanView
    select_related = ("single_select_field",)
    prefetch_related = ("viewsort_set",)

    def check_view(self, view):
        if view.single_select_field is None:
            raise KanbanViewHasNoSingleSelectField()

    def build_payload(
        self, request, view, model, queryset, hidden_field_ids, query_params
    ):
        grouped = _fetch_stacks(view, queryset, query_params["paging"])
        rows = serialize_grouped_rows(
            request, model, grouped, exclude_field_ids=hidden_field_ids
        )
        return {"rows": rows}, all_rows(grouped)

    @extend_schema(
        parameters=[
            view_id_parameter(),
            include_parameter("field_options", "row_metadata"),
            *KANBAN_QUERY_PARAMETERS,
            *ADHOC_FILTERS_API_PARAMS_NO_COMBINE,
        ],
        tags=["Database table kanban view"],
        operation_id="list_database_table_kanban_view_rows",
        description=(
            "Lists the rows of the view's table grouped by the options of the single "
            "select field of the kanban view. The `null` key contains the rows "
            "without a value."
        ),
        responses={
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_KANBAN_VIEW_HAS_NO_SINGLE_SELECT_FIELD",
                    "ERROR_INVALID_SELECT_OPTION_PARAMETER",
                    "ERROR_PAGE_SIZE_LIMIT",
                    "ERROR_FILTER_FIELD_NOT_FOUND",
                    "ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST",
                    "ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD",
                    "ERROR_FILTERS_PARAM_VALIDATION_ERROR",
                ]
            ),
            404: get_error_schema(["ERROR_KANBAN_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(_EXCEPTIONS)
    @allowed_includes("field_options", "row_metadata")
    def get(self, request: Request, view_id: int, field_options: bool, row_metadata):
        paging = parse_kanban_paging(request)
        return self.list_rows(
            request, view_id, field_options, row_metadata, {"paging": paging}
        )


class PublicKanbanViewView(PublicExtraViewRowsView):
    view_model = KanbanView
    applies_saved_sorts = True

    def check_view(self, view):
        if view.single_select_field is None:
            raise KanbanViewHasNoSingleSelectField()

    def get_queryset_options(self, request, query_params):
        return {"order_by": request.GET.get("order_by")}

    def build_payload(self, request, view, model, queryset, field_ids, query_params):
        grouped = _fetch_stacks(view, queryset, query_params["paging"])
        return {
            "rows": serialize_grouped_rows(
                request, model, grouped, field_ids=list(field_ids)
            )
        }

    @extend_schema(
        parameters=[
            slug_parameter(),
            include_parameter("field_options"),
            OpenApiParameter(
                name="order_by",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
                description="Replaces the sorts of the view by the provided field "
                "ids separated by comma. Prepend `-` for descending order.",
            ),
            *KANBAN_QUERY_PARAMETERS,
            *ADHOC_FILTERS_API_PARAMS,
        ],
        tags=["Database table kanban view"],
        operation_id="public_list_database_table_kanban_view_rows",
        description=(
            "Lists the rows of the publicly shared kanban view grouped by the "
            "options of its single select field."
        ),
        responses={
            400: get_error_schema(
                [
                    "ERROR_KANBAN_VIEW_HAS_NO_SINGLE_SELECT_FIELD",
                    "ERROR_INVALID_SELECT_OPTION_PARAMETER",
                    "ERROR_PAGE_SIZE_LIMIT",
                    "ERROR_ORDER_BY_FIELD_NOT_FOUND",
                    "ERROR_ORDER_BY_FIELD_NOT_POSSIBLE",
                ]
            ),
            401: get_error_schema(["ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW"]),
            404: get_error_schema(["ERROR_KANBAN_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(_EXCEPTIONS)
    @transaction.atomic
    @allowed_includes("field_options")
    def get(self, request: Request, slug: str, field_options: bool):
        paging = parse_kanban_paging(request)
        return self.list_rows(request, slug, field_options, {"paging": paging})
