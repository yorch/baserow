from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from django.db.models import QuerySet

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from baserow.api.errors import ERROR_USER_NOT_IN_GROUP
from baserow.contrib.database.api.fields.errors import (
    ERROR_FIELD_DOES_NOT_EXIST,
    ERROR_FILTER_FIELD_NOT_FOUND,
)
from baserow.contrib.database.api.rows.serializers import (
    RowSerializer,
    get_row_serializer_class,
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
    parse_limit_linked_items_params,
    serialize_rows_metadata,
    serialize_view_field_options,
)
from baserow.contrib.database.fields.exceptions import (
    FieldDoesNotExist,
    FilterFieldNotFound,
)
from baserow.contrib.database.fields.field_sortings import serialize_sorts_to_string
from baserow.contrib.database.table.operations import ListRowsDatabaseTableOperationType
from baserow.contrib.database.views.exceptions import (
    NoAuthorizationToPubliclySharedView,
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

# The errors every rows listing endpoint of the extra view types can raise. The
# view type specific errors are added by the endpoints themselves.
SHARED_LISTING_EXCEPTIONS = {
    UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
    FilterFieldNotFound: ERROR_FILTER_FIELD_NOT_FOUND,
    ViewFilterTypeDoesNotExist: ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST,
    ViewFilterTypeNotAllowedForField: ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD,
    FieldDoesNotExist: ERROR_FIELD_DOES_NOT_EXIST,
    NoAuthorizationToPubliclySharedView: ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW,
}


def view_id_parameter() -> OpenApiParameter:
    return OpenApiParameter(
        name="view_id",
        location=OpenApiParameter.PATH,
        type=OpenApiTypes.INT,
        description="Returns only rows that belong to the related view's table.",
    )


def slug_parameter() -> OpenApiParameter:
    return OpenApiParameter(
        name="slug",
        location=OpenApiParameter.PATH,
        type=OpenApiTypes.STR,
        description="Returns only rows that belong to the related view.",
    )


def include_parameter(*values: str) -> OpenApiParameter:
    allowed = " and ".join(f"`{value}`" for value in values)
    return OpenApiParameter(
        name="include",
        location=OpenApiParameter.QUERY,
        type=OpenApiTypes.STR,
        description=f"A comma separated list allowing the values of {allowed}.",
    )


def apply_default_public_sorts(
    view, queryset: QuerySet, publicly_visible_field_options: Iterable
) -> QuerySet:
    """
    The public rows queryset only applies the saved view sorts when a group by is
    requested. For views that expose their sorts (kanban, timeline) the saved sorts
    on publicly visible fields must be applied when no ad-hoc ordering was provided.
    """

    visible_ids: Set[int] = {o.field_id for o in publicly_visible_field_options}
    sorts_string = serialize_sorts_to_string(
        sort for sort in view.viewsort_set.all() if sort.field_id in visible_ids
    )
    if not sorts_string:
        return queryset
    return queryset.order_by_fields_string(sorts_string, False, visible_ids)


def serialize_grouped_rows(
    request,
    model,
    grouped: Dict[str, Dict[str, Any]],
    field_ids: Optional[List[int]] = None,
    exclude_field_ids: Optional[Iterable[int]] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    Serializes the rows of grouped results (`{key: {count, results}}`) using the
    regular row serializer, so the output matches every other rows endpoint.
    """

    serializer_class = get_row_serializer_class(
        model,
        RowSerializer,
        is_response=True,
        field_ids=field_ids,
        exclude_field_ids=exclude_field_ids,
        extra_kwargs={"limit_linked_items": parse_limit_linked_items_params(request)},
    )
    return {
        key: {
            "count": value["count"],
            "results": serializer_class(value["results"], many=True).data,
        }
        for key, value in grouped.items()
    }


def all_rows(grouped: Dict[str, Dict[str, Any]]) -> List[Any]:
    return [row for value in grouped.values() for row in value["results"]]


class ExtraViewRowsView(APIView):
    """
    Skeleton of the endpoints that list the rows of a view of an extra view type for
    a signed in user. A subclass names its view model and implements `build_payload`;
    its `get` method only declares the schema and the query parameters and then
    delegates to `list_rows`.
    """

    permission_classes = (AllowAny,)

    view_model = None
    select_related: Tuple[str, ...] = ()
    prefetch_related: Tuple[str, ...] = ()
    # Whether the `order_by` query parameter is applied to the rows.
    accepts_order_by = False

    def check_view(self, view) -> None:
        """Raises when the settings of the view don't allow listing its rows."""

    def build_payload(
        self, request, view, model, queryset, hidden_field_ids, query_params
    ) -> Tuple[Dict[str, Any], Optional[list]]:
        """
        :return: The response body and the rows it contains. The rows are `None` when
            the body is final and must not be extended with field options and row
            metadata.
        """

        raise NotImplementedError

    def list_rows(
        self,
        request: Request,
        view_id: int,
        field_options: bool,
        row_metadata: bool,
        query_params: Dict[str, Any],
    ) -> Response:
        base_queryset = self.view_model.objects.select_related(
            *self.select_related
        ).prefetch_related(*self.prefetch_related)
        view = ViewHandler().get_view_as_user(
            request.user, view_id, self.view_model, base_queryset=base_queryset
        )
        check_permissions_with_view_fallback(
            ListRowsDatabaseTableOperationType.type,
            ListViewRowsOperationType.type,
            request.user,
            view.table,
            view,
        )
        self.check_view(view)

        model = view.table.get_model()
        hidden_field_ids = get_hidden_field_ids_for_view_user(request.user, view)
        queryset = get_view_filtered_queryset(
            request.user,
            view,
            AdHocFilters.from_request(request),
            request.GET.get("order_by") if self.accepts_order_by else None,
            query_params,
            model=model,
            hidden_field_ids=hidden_field_ids,
        )

        payload, rows = self.build_payload(
            request, view, model, queryset, hidden_field_ids, query_params
        )
        if rows is None:
            return Response(payload)

        if field_options:
            payload.update(
                serialize_view_field_options(
                    view, model, exclude_field_ids=hidden_field_ids
                )
            )
        if row_metadata:
            payload["row_metadata"] = serialize_rows_metadata(request.user, view, rows)
        view_loaded.send(
            sender=self,
            table=view.table,
            view=view,
            table_model=model,
            user=request.user,
        )
        return Response(payload)


class PublicExtraViewRowsView(APIView):
    """
    Skeleton of the endpoints that list the rows of a publicly shared view of an
    extra view type. Only the fields that are visible in the shared view are exposed.
    """

    permission_classes = (AllowAny,)

    view_model = None
    # Saved sorts are not applied by the core to the public rows, unless an ad hoc
    # `order_by` replaces them, which is why views that expose them opt in here.
    applies_saved_sorts = False

    def check_view(self, view) -> None:
        """Raises when the settings of the view don't allow listing its rows."""

    def get_queryset_options(self, request, query_params) -> Dict[str, Any]:
        """The extra keyword arguments to build the public rows queryset with."""

        return {}

    def build_payload(
        self, request, view, model, queryset, field_ids, query_params
    ) -> Dict[str, Any]:
        raise NotImplementedError

    def list_rows(
        self,
        request: Request,
        slug: str,
        field_options: bool,
        query_params: Dict[str, Any],
    ) -> Response:
        view = ViewHandler().get_public_view_by_slug(
            request.user,
            slug,
            self.view_model,
            authorization_token=get_public_view_authorization_token(request),
        )
        self.check_view(view)

        model = view.table.get_model()
        options = self.get_queryset_options(request, query_params)
        (
            queryset,
            field_ids,
            visible_field_options,
        ) = ViewHandler().get_public_rows_queryset_and_field_ids(
            view,
            adhoc_filters=AdHocFilters.from_request(request),
            table_model=model,
            view_type=view_type_registry.get_by_model(view),
            **options,
        )
        if self.applies_saved_sorts and options.get("order_by") is None:
            queryset = apply_default_public_sorts(view, queryset, visible_field_options)

        payload = self.build_payload(
            request, view, model, queryset, field_ids, query_params
        )
        if field_options:
            payload.update(
                serialize_view_field_options(
                    view,
                    model,
                    create_if_missing=False,
                    context={"field_options": visible_field_options},
                )
            )
        return Response(payload)
