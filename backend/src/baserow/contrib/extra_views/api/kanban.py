from typing import List, Optional

from django.conf import settings
from django.db import transaction

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from baserow.api.decorators import allowed_includes, map_exceptions
from baserow.api.errors import ERROR_USER_NOT_IN_GROUP
from baserow.api.pagination import raise_page_size_limit_exceeded
from baserow.api.schemas import get_error_schema
from baserow.contrib.database.api.constants import (
    ADHOC_FILTERS_API_PARAMS,
    ADHOC_FILTERS_API_PARAMS_NO_COMBINE,
    LIMIT_LINKED_ITEMS_API_PARAM,
)
from baserow.contrib.database.api.fields.errors import (
    ERROR_FIELD_DOES_NOT_EXIST,
    ERROR_FILTER_FIELD_NOT_FOUND,
    ERROR_ORDER_BY_FIELD_NOT_FOUND,
    ERROR_ORDER_BY_FIELD_NOT_POSSIBLE,
)
from baserow.contrib.database.api.views.errors import (
    ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW,
    ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST,
    ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD,
)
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
from baserow.contrib.database.views.registries import view_type_registry
from baserow.contrib.database.views.signals import view_loaded
from baserow.contrib.database.views.utils import check_permissions_with_view_fallback
from baserow.core.exceptions import UserNotInWorkspace

from ..constants import KANBAN_DEFAULT_STACK_LIMIT
from ..exceptions import (
    InvalidSelectOptionParameter,
    KanbanViewHasNoSingleSelectField,
)
from ..handler import KanbanHandler, SelectOptionStackSettings
from ..models import KanbanView
from .common import all_rows, apply_default_public_sorts, serialize_grouped_rows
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
    UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
    ViewDoesNotExist: ERROR_KANBAN_DOES_NOT_EXIST,
    KanbanViewHasNoSingleSelectField: ERROR_KANBAN_VIEW_HAS_NO_SINGLE_SELECT_FIELD,
    InvalidSelectOptionParameter: ERROR_INVALID_SELECT_OPTION_PARAMETER,
    FilterFieldNotFound: ERROR_FILTER_FIELD_NOT_FOUND,
    ViewFilterTypeDoesNotExist: ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST,
    ViewFilterTypeNotAllowedForField: ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD,
    OrderByFieldNotFound: ERROR_ORDER_BY_FIELD_NOT_FOUND,
    OrderByFieldNotPossible: ERROR_ORDER_BY_FIELD_NOT_POSSIBLE,
    FieldDoesNotExist: ERROR_FIELD_DOES_NOT_EXIST,
    NoAuthorizationToPubliclySharedView: ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW,
}


class KanbanViewView(APIView):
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
        """Lists the rows of the kanban view grouped by select option."""

        adhoc_filters = AdHocFilters.from_request(request)
        default_limit, default_offset, stack_settings = parse_kanban_paging(request)

        view = ViewHandler().get_view_as_user(
            request.user,
            view_id,
            KanbanView,
            base_queryset=KanbanView.objects.select_related(
                "single_select_field"
            ).prefetch_related("viewsort_set"),
        )
        check_permissions_with_view_fallback(
            ListRowsDatabaseTableOperationType.type,
            ListViewRowsOperationType.type,
            request.user,
            view.table,
            view,
        )
        if view.single_select_field is None:
            raise KanbanViewHasNoSingleSelectField()

        model = view.table.get_model()
        hidden_field_ids = get_hidden_field_ids_for_view_user(request.user, view)
        queryset = get_view_filtered_queryset(
            request.user,
            view,
            adhoc_filters,
            None,
            {},
            model=model,
            hidden_field_ids=hidden_field_ids,
        )

        grouped = KanbanHandler.get_rows_grouped_by_single_select_field(
            view.single_select_field,
            queryset,
            default_limit,
            default_offset,
            stack_settings,
        )
        rows = all_rows(grouped)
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
                request.user, view, rows
            )

        view_loaded.send(
            sender=self,
            table=view.table,
            view=view,
            table_model=model,
            user=request.user,
        )
        return Response(response)


class PublicKanbanViewView(APIView):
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
        """Lists the rows of a public kanban view grouped by select option."""

        adhoc_filters = AdHocFilters.from_request(request)
        order_by = request.GET.get("order_by")
        default_limit, default_offset, stack_settings = parse_kanban_paging(request)

        view = ViewHandler().get_public_view_by_slug(
            request.user,
            slug,
            KanbanView,
            authorization_token=get_public_view_authorization_token(request),
        )
        if view.single_select_field is None:
            raise KanbanViewHasNoSingleSelectField()

        view_type = view_type_registry.get_by_model(view)
        model = view.table.get_model()
        (
            queryset,
            field_ids,
            publicly_visible_field_options,
        ) = ViewHandler().get_public_rows_queryset_and_field_ids(
            view,
            order_by=order_by,
            adhoc_filters=adhoc_filters,
            table_model=model,
            view_type=view_type,
        )
        if order_by is None:
            queryset = apply_default_public_sorts(
                view, queryset, publicly_visible_field_options
            )

        grouped = KanbanHandler.get_rows_grouped_by_single_select_field(
            view.single_select_field,
            queryset,
            default_limit,
            default_offset,
            stack_settings,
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
