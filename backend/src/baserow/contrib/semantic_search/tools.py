"""
Semantic search tools, shared by the MCP server. A field with semantic search enabled
has its text indexed by meaning, so the rows can be found by what they are about
instead of by the words they use.
"""

from typing import Annotated, Any

from django.conf import settings
from django.db import transaction

from pydantic import Field

from baserow.contrib.database.api.rows.serializers import (
    serialize_rows_for_response,
)
from baserow.contrib.database.fields.actions import UpdateFieldActionType
from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.fields.models import Field as BaserowField
from baserow.contrib.database.table.handler import TableHandler
from baserow.contrib.database.table.operations import (
    ListRowsDatabaseTableOperationType,
)
from baserow.contrib.database.tools.rows import _rows_queryset
from baserow.contrib.database.tools.tables import get_table
from baserow.core.embeddings import EmbeddingsServiceError
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.errors import ToolFailedError, ToolInputError
from baserow.core.tools.results import fit_result

from .handler import SemanticSearchHandler

MAX_RESULTS = 50


def _check_available() -> None:
    if not SemanticSearchHandler.is_available():
        raise ToolFailedError(
            "Semantic search needs pgvector and an embeddings service, which this "
            "instance doesn't have."
        )


@tool_execution
def get_semantic_search_status(
    ctx: ToolContext,
    table_id: Annotated[int, Field(ge=1, description="The id of the table.")],
) -> dict[str, Any]:
    """
    Show whether semantic search works on this instance, and which text fields of a
    table have it enabled, with the status of their indexing.
    """

    table = get_table(ctx, table_id, ListRowsDatabaseTableOperationType.type)
    fields = (
        BaserowField.objects.filter(table=table, trashed=False)
        .select_related("semantic_search")
        .order_by("order", "id")
    )
    items = []
    for field in fields:
        specific = field.specific
        enabled = SemanticSearchHandler.is_enabled(specific)
        compatible = SemanticSearchHandler.is_compatible(specific)
        if not enabled and not compatible:
            continue
        items.append(
            {
                "field_id": field.id,
                "name": field.name,
                "enabled": enabled,
                "status": SemanticSearchHandler.get_status(specific),
            }
        )
    return {"available": SemanticSearchHandler.is_available(), "fields": items}


@tool_execution
def set_semantic_search(
    ctx: ToolContext,
    field_id: Annotated[int, Field(ge=1, description="The id of a text field.")],
    enabled: Annotated[
        bool,
        Field(description="True to index the field in the background, false to stop."),
    ],
) -> dict[str, Any]:
    """
    Turn semantic search on or off for a text field. Turning it on indexes every row
    in the background, so the rows can be found with semantic_search_rows once the
    status is ready.
    """

    if enabled:
        _check_available()
    tables = TableHandler().list_workspace_tables(ctx.user, ctx.workspace)
    field = FieldHandler().get_field(
        field_id, base_queryset=BaserowField.objects.filter(table__in=tables)
    )
    field = field.specific
    if enabled and not SemanticSearchHandler.is_compatible(field):
        raise ToolInputError("Semantic search only works on text fields.")
    with transaction.atomic():
        UpdateFieldActionType.do(ctx.user, field, semantic_search_enabled=enabled)
    field = FieldHandler().get_field(field_id).specific
    return {
        "field_id": field.id,
        "enabled": SemanticSearchHandler.is_enabled(field),
        "status": SemanticSearchHandler.get_status(field),
    }


@tool_execution
def reindex_semantic_search(
    ctx: ToolContext,
    field_id: Annotated[int, Field(ge=1, description="The id of the field.")],
) -> dict[str, Any]:
    """
    Index all the rows of a field with semantic search enabled again in the
    background, for example after its status shows an error.
    """

    _check_available()
    tables = TableHandler().list_workspace_tables(ctx.user, ctx.workspace)
    field = (
        FieldHandler()
        .get_field(
            field_id, base_queryset=BaserowField.objects.filter(table__in=tables)
        )
        .specific
    )
    from baserow.contrib.database.fields.operations import UpdateFieldOperationType
    from baserow.core.handler import CoreHandler

    CoreHandler().check_permissions(
        ctx.user,
        UpdateFieldOperationType.type,
        workspace=ctx.workspace,
        context=field,
    )
    if not SemanticSearchHandler.is_enabled(field):
        raise ToolInputError("Semantic search isn't enabled for the field.")
    SemanticSearchHandler.reindex(field)
    return {
        "field_id": field.id,
        "status": SemanticSearchHandler.get_status(
            FieldHandler().get_field(field_id).specific
        ),
    }


@tool_execution
def semantic_search_rows(
    ctx: ToolContext,
    table_id: Annotated[int, Field(ge=1, description="The id of the table.")],
    query: Annotated[
        str,
        Field(
            min_length=1,
            max_length=1000,
            description="What to look for, in natural language.",
        ),
    ],
    field_ids: Annotated[
        list[int] | None,
        Field(
            description="Only search these fields. All the fields with semantic "
            "search enabled when omitted."
        ),
    ] = None,
    view_id: Annotated[
        int | None,
        Field(ge=1, description="Only search the rows this view shows."),
    ] = None,
    limit: Annotated[
        int, Field(ge=1, le=MAX_RESULTS, description="The most rows to return.")
    ] = 10,
    min_similarity: Annotated[
        float | None,
        Field(ge=0, le=1, description="Leave out rows that are less similar."),
    ] = None,
) -> dict[str, Any]:
    """
    Find the rows of a table that match the meaning of a query, also when they use
    other words, best match first. It only searches fields with semantic search
    enabled, see get_semantic_search_status. Each result holds the row, the
    similarity and the relevance of the match.
    """

    _check_available()
    table = get_table(ctx, table_id, ListRowsDatabaseTableOperationType.type)
    fields = SemanticSearchHandler.get_fields_to_search(table.id, field_ids)
    if field_ids is not None:
        missing = set(field_ids) - {field.id for field in fields}
        if missing:
            raise ToolInputError(
                f"Semantic search isn't enabled for the fields {sorted(missing)}."
            )
    if not fields:
        raise ToolInputError(
            "The table has no fields with semantic search enabled.",
            hint="Enable it with set_semantic_search.",
        )
    model, queryset = _rows_queryset(ctx, table, view_id, None, None)
    try:
        matches = SemanticSearchHandler.search(
            [field.specific for field in fields],
            query,
            queryset,
            limit=limit,
            min_similarity=min_similarity,
        )
    except EmbeddingsServiceError as exc:
        raise ToolFailedError(f"The embeddings service failed: {exc}") from exc
    rows = {row.id: row for row in queryset.filter(id__in=[m.row_id for m in matches])}
    ordered = [match for match in matches if match.row_id in rows]
    serialized = {
        row["id"]: row
        for row in serialize_rows_for_response(
            list(rows.values()), model, user_field_names=True
        )
    }
    field_names = {field.id: field.name for field in fields}
    result = {
        "results": [
            {
                "row": serialized[match.row_id],
                "similarity": match.similarity,
                "relevance": match.relevance,
                "best_field": field_names.get(match.field_id),
            }
            for match in ordered
        ]
    }
    return fit_result(result, settings.BASEROW_MCP_MAX_RESPONSE_CHARS)
