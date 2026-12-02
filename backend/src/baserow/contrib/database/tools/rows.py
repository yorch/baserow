"""
Row tools shared by the clients that act for a user. Rows are read and written with
user field names and validated like the REST API's batch endpoints, and every tool
checks the table permission its REST endpoint checks.
"""

import json
from typing import Annotated, Any

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Count

from pydantic import BaseModel, ConfigDict, Field

from baserow.api.exceptions import RequestBodyValidationException
from baserow.api.utils import validate_data
from baserow.contrib.database.api.rows.serializers import (
    RowHistorySerializer,
    get_batch_row_serializer_class,
    get_row_serializer_class,
    serialize_rows_for_response,
)
from baserow.contrib.database.rows.actions import (
    CreateRowsActionType,
    DeleteRowsActionType,
    MoveRowActionType,
    UpdateRowsActionType,
)
from baserow.contrib.database.rows.exceptions import RowDoesNotExist
from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.database.rows.history import RowHistoryHandler
from baserow.contrib.database.rows.operations import (
    DeleteDatabaseRowOperationType,
    MoveRowDatabaseRowOperationType,
    ReadDatabaseRowHistoryOperationType,
    UpdateDatabaseRowOperationType,
)
from baserow.contrib.database.table.models import GeneratedTableModel, Table
from baserow.contrib.database.table.operations import (
    CreateRowDatabaseTableOperationType,
    ListRowsDatabaseTableOperationType,
)
from baserow.contrib.database.tools.tables import get_table
from baserow.contrib.database.views.exceptions import ViewDoesNotExist
from baserow.contrib.database.views.filters import AdHocFilters
from baserow.contrib.database.views.handler import ViewHandler
from baserow.contrib.database.views.registries import view_aggregation_type_registry
from baserow.contrib.database.views.utils import (
    AnnotatedAggregation,
    DistributionAggregation,
)
from baserow.core.exceptions import InstanceTypeDoesNotExist
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.errors import ToolInputError
from baserow.core.tools.results import fit_result


class RowUpdate(BaseModel):
    """A row to update: its id, and its new values by field name."""

    model_config = ConfigDict(extra="allow")

    id: int = Field(..., description="The row ID.")


def _check_field_names(model: type[GeneratedTableModel], rows: list[dict]) -> None:
    """
    Checks that every key of every row is ``id`` or a field name.

    :raises DjangoValidationError: When a key is neither.
    """

    names = [info["field"].name for info in model._field_objects.values()]
    for row in rows:
        for key in row:
            if key != "id" and key not in names:
                raise DjangoValidationError(
                    f"Unknown field name '{key}'. Available fields: {names}"
                )


def _validate_rows(
    model: type[GeneratedTableModel], rows: list[dict], update: bool = False
) -> list[dict]:
    """
    Validates rows keyed by field names with the REST API's row serializer, so a
    value the API would refuse gets the same message.

    :return: The validated rows, keyed by internal column names.
    :raises DjangoValidationError: When a key isn't a field name.
    :raises RequestBodyValidationException: When a value is invalid, with the
        errors of each row under ``rows``.
    """

    _check_field_names(model, rows)
    extra = {"include_id": True, "required_fields": ["id"]} if update else {}
    row_serializer = get_row_serializer_class(model, user_field_names=True, **extra)
    try:
        data = validate_data(
            get_batch_row_serializer_class(row_serializer),
            {"items": rows},
            partial=True,
            return_validated=True,
        )
    except RequestBodyValidationException as exc:
        detail = exc.detail["detail"]
        detail = detail.get("items", detail) if isinstance(detail, dict) else detail
        raise RequestBodyValidationException({"rows": detail}) from exc
    return data["items"]


def _fields_by_name(model, names: list[str] | None) -> list[int] | None:
    """The ids of the fields with these names, None when no names are given."""

    if not names:
        return None
    by_name = {info["field"].name: fid for fid, info in model._field_objects.items()}
    unknown = [name for name in names if name not in by_name]
    if unknown:
        raise ToolInputError(
            f"Unknown field names {unknown}.", hint=f"Fields: {sorted(by_name)}."
        )
    return [by_name[name] for name in names]


def _order_string(order_by: list[str]) -> str:
    """Joins field names, each optionally starting with - for descending."""

    parts = []
    for item in order_by:
        sign = "-" if item.startswith("-") else ""
        name = item.lstrip("-+")
        parts.append(f'{sign}"{name}"' if "," in name else f"{sign}{name}")
    return ",".join(parts)


def _rows_queryset(
    ctx: ToolContext,
    table: Table,
    view_id: int | None,
    filters: dict[str, Any] | None,
    search: str | None,
):
    """
    The rows of a table the way the REST API lists them: the view's filters and
    sorts, then ad hoc filters and search.

    :return: The model and the queryset.
    """

    model = table.get_model()
    queryset = model.objects.all().enhance_by_fields()
    if view_id is not None:
        view_handler = ViewHandler()
        view = view_handler.get_view_as_user(ctx.user, view_id)
        if view.table_id != table.id:
            raise ViewDoesNotExist()
        queryset = view_handler.apply_filters(view, queryset)
        queryset = view_handler.apply_ordering(view, queryset)
    if filters:
        adhoc = AdHocFilters.from_dict(
            {"filter_type": "AND", **filters}, user_field_names=True
        )
        if adhoc.has_any_filters:
            queryset = adhoc.apply_to_queryset(model, queryset)
    if search:
        queryset = queryset.search_all_fields(search)
    return model, queryset


FILTERS_DESCRIPTION = (
    "Optional ad hoc filters: {'filter_type': 'AND' or 'OR', 'filters': "
    "[{'field': '<field name>', 'type': 'equal', 'value': 'x'}], 'groups': [nested "
    "objects with the same shape]}. Filter types are the ones of the UI, like "
    "equal, not_equal, contains, contains_not, higher_than, lower_than, "
    "date_is, boolean, empty, not_empty, single_select_equal, link_row_has. "
    "They apply on top of the view's filters."
)


@tool_execution
def list_table_rows(
    ctx: ToolContext,
    table_id: Annotated[
        int, Field(description="The ID of the table to list rows from.")
    ],
    search: Annotated[
        str | None, Field(description="Optional search term to filter rows.")
    ] = None,
    page: Annotated[int, Field(description="Page number (1-based).")] = 1,
    size: Annotated[int, Field(description="Maximum number of rows to return.")] = 100,
    view_id: Annotated[
        int | None,
        Field(description="Return the rows as this view of the table shows them."),
    ] = None,
    filters: Annotated[
        dict[str, Any] | None, Field(description=FILTERS_DESCRIPTION)
    ] = None,
    order_by: Annotated[
        list[str] | None,
        Field(
            description="Field names to sort by, in order. Prefix a name with - for "
            "descending. Replaces the view's sorting."
        ),
    ] = None,
    include_fields: Annotated[
        list[str] | None,
        Field(description="Only return these fields, by name. The id is always kept."),
    ] = None,
    exclude_fields: Annotated[
        list[str] | None, Field(description="Leave these fields out, by name.")
    ] = None,
) -> dict[str, Any]:
    """
    List rows from a table with optional search, filters, sorting, a view and field
    selection. Returns count (all matching rows), results (one page, with
    user-facing field names as keys) and has_more. A page is cut when it would be
    too long for the model, and then truncated is true: ask for a smaller size or
    fewer fields.
    """

    table = get_table(ctx, table_id, ListRowsDatabaseTableOperationType.type)
    page = max(1, page)
    size = max(1, min(size, settings.ROW_PAGE_SIZE_LIMIT))
    model, queryset = _rows_queryset(ctx, table, view_id, filters, search)
    if order_by:
        queryset = queryset.order_by_fields_string(_order_string(order_by), True)
    elif view_id is None:
        queryset = queryset.order_by("order", "id")

    field_ids = _fields_by_name(model, include_fields)
    if exclude_fields:
        excluded = set(_fields_by_name(model, exclude_fields))
        field_ids = [
            f for f in (field_ids or list(model._field_objects)) if f not in excluded
        ]
    count = queryset.count()
    rows = list(queryset[(page - 1) * size : page * size])
    result = {
        "count": count,
        "results": list(
            serialize_rows_for_response(
                rows, model, user_field_names=True, field_ids=field_ids
            )
        ),
        "page": page,
        "has_more": page * size < count,
    }
    return fit_result(result, settings.BASEROW_MCP_MAX_RESPONSE_CHARS)


@tool_execution
def count_rows(
    ctx: ToolContext,
    table_id: Annotated[int, Field(description="The ID of the table.")],
    view_id: Annotated[
        int | None, Field(description="Count the rows this view shows.")
    ] = None,
    filters: Annotated[
        dict[str, Any] | None, Field(description=FILTERS_DESCRIPTION)
    ] = None,
    search: Annotated[str | None, Field(description="Optional search term.")] = None,
) -> dict[str, int]:
    """Count the rows of a table, optionally of a view, filtered or searched."""

    table = get_table(ctx, table_id, ListRowsDatabaseTableOperationType.type)
    _, queryset = _rows_queryset(ctx, table, view_id, filters, search)
    return {"count": queryset.count()}


class AggregationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(..., description="The name of the field to aggregate.")
    type: str = Field(
        ...,
        description="The aggregation, like empty_count, not_empty_count, "
        "unique_count, min, max, sum, average, median, std_dev, variance, range "
        "or distribution. Not every type fits every field type.",
    )


@tool_execution
def aggregate_rows(
    ctx: ToolContext,
    table_id: Annotated[int, Field(description="The ID of the table.")],
    aggregations: Annotated[
        list[AggregationItem],
        Field(min_length=1, max_length=25, description="The values to compute."),
    ],
    view_id: Annotated[
        int | None, Field(description="Aggregate the rows this view shows.")
    ] = None,
    filters: Annotated[
        dict[str, Any] | None, Field(description=FILTERS_DESCRIPTION)
    ] = None,
    search: Annotated[str | None, Field(description="Optional search term.")] = None,
) -> dict[str, Any]:
    """
    Compute summaries over the rows of a table, like the footer of a grid view: for
    each requested field and aggregation type its value, in results keyed by
    '<field name>:<type>'. Also returns the total number of rows aggregated.
    """

    table = get_table(ctx, table_id, ListRowsDatabaseTableOperationType.type)
    model, queryset = _rows_queryset(ctx, table, view_id, filters, search)
    by_name = {info["field"].name: info for info in model._field_objects.values()}

    annotated = {}
    distributions = {}
    for index, item in enumerate(aggregations):
        info = by_name.get(item.field)
        if info is None:
            raise ToolInputError(
                f"Unknown field name '{item.field}'.",
                hint=f"Fields: {sorted(by_name)}.",
            )
        try:
            aggregation_type = view_aggregation_type_registry.get(item.type)
        except InstanceTypeDoesNotExist:
            raise ToolInputError(
                f"Unknown aggregation '{item.type}'.",
                hint=f"Types: {sorted(view_aggregation_type_registry.registry)}.",
            )
        field = info["field"]
        if not aggregation_type.field_is_compatible(field):
            raise ToolInputError(
                f"The aggregation '{item.type}' doesn't support the "
                f"{info['type'].type} field '{field.name}'."
            )
        db_column = field.db_column
        aggregation = aggregation_type.get_aggregation(
            db_column, model._meta.get_field(db_column), field
        )
        key = f"a{index}"
        if isinstance(aggregation, AnnotatedAggregation):
            queryset = queryset.annotate(**aggregation.annotations)
            annotated[key] = aggregation.aggregation
        elif isinstance(aggregation, DistributionAggregation):
            distributions[key] = aggregation.calculate(queryset.all())
        else:
            annotated[key] = aggregation
    values = queryset.aggregate(total=Count("id", distinct=True), **annotated)
    values.update(distributions)
    result = {
        "total": values.pop("total"),
        "results": {
            f"{item.field}:{item.type}": values[f"a{index}"]
            for index, item in enumerate(aggregations)
        },
    }
    # Decimals and dates become the strings the REST API answers with.
    return json.loads(json.dumps(result, cls=DjangoJSONEncoder))


@tool_execution
def get_row(
    ctx: ToolContext,
    table_id: Annotated[int, Field(description="The ID of the table.")],
    row_id: Annotated[int, Field(description="The ID of the row.")],
) -> dict[str, Any]:
    """Get one row of a table by its ID, with user-facing field names as keys."""

    table = get_table(ctx, table_id, ListRowsDatabaseTableOperationType.type)
    model = table.get_model()
    row = RowHandler().get_row(ctx.user, table, row_id, model=model)
    return serialize_rows_for_response(row, model, user_field_names=True, many=False)


@tool_execution
def move_row(
    ctx: ToolContext,
    table_id: Annotated[int, Field(description="The ID of the table.")],
    row_id: Annotated[int, Field(description="The ID of the row to move.")],
    before_row_id: Annotated[
        int | None,
        Field(description="Place the row right before this row. Omit for the end."),
    ] = None,
) -> dict[str, Any]:
    """Change the position of a row in the table, before another row or last."""

    table = get_table(ctx, table_id, MoveRowDatabaseRowOperationType.type)
    model = table.get_model()
    before = (
        RowHandler().get_row(ctx.user, table, before_row_id, model=model)
        if before_row_id is not None
        else None
    )
    with transaction.atomic():
        MoveRowActionType.do(ctx.user, table, row_id, before_row=before, model=model)
    return {"moved_row_id": row_id, "before_row_id": before_row_id}


@tool_execution
def list_row_history(
    ctx: ToolContext,
    table_id: Annotated[int, Field(description="The ID of the table.")],
    row_id: Annotated[int, Field(description="The ID of the row.")],
    page: Annotated[int, Field(ge=1, description="The page to return.")] = 1,
    size: Annotated[int, Field(ge=1, le=100, description="Entries a page.")] = 20,
) -> dict[str, Any]:
    """
    List the changes made to a row, newest first: who changed what and when, with
    the values before and after, keyed by field name. field_names lists the changed
    fields.
    """

    table = get_table(ctx, table_id, ReadDatabaseRowHistoryOperationType.type)
    model = table.get_model()
    if not model.objects.filter(id=row_id).exists():
        raise RowDoesNotExist(row_id)
    entries = RowHistoryHandler.list_row_history(ctx.workspace, table_id, row_id)
    total = entries.count()
    page_entries = list(entries[(page - 1) * size : page * size])
    data = RowHistorySerializer(page_entries, many=True).data
    names = {
        f"field_{field_id}": info["field"].name
        for field_id, info in model._field_objects.items()
    }

    def by_name(values):
        return {names.get(key, key): value for key, value in (values or {}).items()}

    return fit_result(
        {
            "count": total,
            "results": [
                {
                    "id": item["id"],
                    "action_type": item["action_type"],
                    "timestamp": item["timestamp"],
                    "actor": dict(item["actor"]),
                    "field_names": [names.get(n, n) for n in entry.field_names],
                    "before": by_name(item["before"]),
                    "after": by_name(item["after"]),
                }
                for item, entry in zip(data, page_entries)
            ],
            "page": page,
            "has_more": page * size < total,
        },
        settings.BASEROW_MCP_MAX_RESPONSE_CHARS,
    )


@tool_execution
def create_rows(
    ctx: ToolContext,
    table_id: Annotated[
        int, Field(description="The ID of the table to create rows in.")
    ],
    rows: Annotated[
        list[dict],
        Field(
            min_length=1,
            max_length=settings.BATCH_ROWS_SIZE_LIMIT,
            description="List of rows to create. Each row is an object mapping "
            "field name to value.",
        ),
    ],
) -> list[dict[str, Any]]:
    """
    Create one or more rows in a table. Call get_table_schema first to learn the
    field names and types. Use user-facing field names as keys, not internal field
    IDs.
    """

    table = get_table(ctx, table_id, CreateRowDatabaseTableOperationType.type)
    model = table.get_model()
    rows_values = _validate_rows(model, rows)
    with transaction.atomic():
        created = CreateRowsActionType.do(ctx.user, table, rows_values, model=model)
    return list(serialize_rows_for_response(created, model, user_field_names=True))


@tool_execution
def update_rows(
    ctx: ToolContext,
    table_id: Annotated[
        int, Field(description="The ID of the table containing the rows.")
    ],
    rows: Annotated[
        list[RowUpdate],
        Field(
            min_length=1,
            max_length=settings.BATCH_ROWS_SIZE_LIMIT,
            description="List of rows to update. Each row must have 'id' plus the "
            "field names and their new values.",
        ),
    ],
) -> list[dict[str, Any]]:
    """
    Update one or more existing rows in a table. Each row must include 'id' plus the
    fields to update. Call get_table_schema first to learn the field names. Use
    user-facing field names as keys, not internal field IDs.
    """

    table = get_table(ctx, table_id, UpdateDatabaseRowOperationType.type)
    model = table.get_model()
    rows_values = _validate_rows(model, [row.model_dump() for row in rows], update=True)
    with transaction.atomic():
        result = UpdateRowsActionType.do(ctx.user, table, rows_values, model=model)
    return list(
        serialize_rows_for_response(result.updated_rows, model, user_field_names=True)
    )


@tool_execution
def delete_rows(
    ctx: ToolContext,
    table_id: Annotated[
        int, Field(description="The ID of the table to delete rows from.")
    ],
    row_ids: Annotated[
        list[int],
        Field(
            min_length=1,
            max_length=settings.BATCH_ROWS_SIZE_LIMIT,
            description="List of row IDs to delete.",
        ),
    ],
) -> str:
    """
    Delete one or more rows from a table by ID. Use list_table_rows to find row IDs
    first.
    """

    table = get_table(ctx, table_id, DeleteDatabaseRowOperationType.type)
    DeleteRowsActionType.do(ctx.user, table, row_ids)
    return "Rows successfully deleted."
