from typing import Any, Dict, Iterable, List, Optional, Set

from django.db.models import QuerySet

from baserow.contrib.database.api.rows.serializers import (
    RowSerializer,
    get_row_serializer_class,
)
from baserow.contrib.database.api.views.utils import parse_limit_linked_items_params
from baserow.contrib.database.fields.field_sortings import serialize_sorts_to_string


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
