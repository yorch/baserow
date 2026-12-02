"""
Row comment tools shared by the clients that act for a user, see
``baserow.core.tools``.
"""

from datetime import datetime, timezone
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from django.db import transaction

from pydantic import BaseModel, Field, StringConstraints

from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.database.table.handler import TableHandler
from baserow.contrib.database.table.models import Table
from baserow.contrib.database.table.operations import (
    ListRowsDatabaseTableOperationType,
)
from baserow.contrib.database.tools.tables import (
    get_database,
    get_table,
    permitted_tables,
)
from baserow.core.handler import CoreHandler
from baserow.core.prosemirror.utils import prosemirror_doc_from_plain_text
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.errors import (
    ToolInputError,
    item_error_message,
    raise_if_permission_denied,
)

from .actions import (
    CreateRowCommentActionType,
    DeleteRowCommentActionType,
    UpdateRowCommentActionType,
)
from .handler import RowCommentHandler, row_comment_to_plain_text
from .models import RowComment
from .operations import (
    CreateRowCommentOperationType,
    DeleteRowCommentOperationType,
    ReadRowCommentsOperationType,
    UpdateRowCommentOperationType,
)

MAX_SEARCH_TABLES = 50
MAX_USER_REFERENCES = 20
MAX_COMMENTS_PER_CALL = 100


def _author_name(comment: RowComment) -> str | None:
    return comment.user.first_name if comment.user else None


def _serialize_comment(comment: RowComment, mentions) -> dict[str, Any]:
    return {
        "id": comment.id,
        "user_id": comment.user_id,
        "user_name": _author_name(comment),
        "text": row_comment_to_plain_text(comment.message),
        "mentions": [{"id": user.id, "name": user.first_name} for user in mentions],
        "created_on": comment.created_on.isoformat(),
        "edited": comment.updated_on > comment.created_on,
    }


@tool_execution
def list_row_comments(
    ctx: ToolContext,
    table_id: Annotated[int, Field(description="The ID of the table of the row.")],
    row_id: Annotated[int, Field(description="The ID of the row.")],
    page: Annotated[int, Field(ge=1, description="Page number (1-based).")] = 1,
    size: Annotated[
        int, Field(ge=1, le=100, description="Maximum number of comments to return.")
    ] = 20,
) -> dict[str, Any]:
    """
    List the comments posted on a row, newest first. The text is plain text.
    """

    table = get_table(ctx, table_id, ReadRowCommentsOperationType.type)
    RowHandler().has_row(ctx.user, table, row_id, raise_error=True)
    queryset = RowCommentHandler.get_comments(
        ctx.user, table.id, row_id, include_trash=False
    )
    count = queryset.count()
    comments = list(
        queryset.prefetch_related("mentions")[(page - 1) * size : page * size]
    )
    mentions_by_comment = _mentions_of(comments)
    return {
        "comments": [
            _serialize_comment(comment, mentions_by_comment.get(comment.id, []))
            for comment in comments
        ],
        "count": count,
    }


def _mentions_of(comments: list[RowComment]) -> dict[int, list]:
    """The mentioned users of the comments, identities included."""

    from django.contrib.auth import get_user_model

    User = get_user_model()
    through = RowComment.mentions.through
    links = list(
        through.objects.filter(rowcomment_id__in=[c.id for c in comments]).values_list(
            "rowcomment_id", "user_id"
        )
    )
    users = {
        user.id: user
        for user in User.objects_and_identities.filter(
            id__in={user_id for _, user_id in links}
        )
    }
    result: dict[int, list] = {}
    for comment_id, user_id in links:
        if user_id in users:
            result.setdefault(comment_id, []).append(users[user_id])
    return result


def _resolve_user_references(
    ctx: ToolContext, references: list[int | str] | None
) -> list[int]:
    if not references:
        return []
    collaborators = CoreHandler().get_workspace_collaborators(
        ctx.workspace, include_identities=True
    )
    ids: list[int] = []
    for reference in references:
        if isinstance(reference, int):
            ids.append(ctx.user.id if reference == 0 else reference)
            continue
        matches = list(
            collaborators.filter(first_name__icontains=reference.strip()).values_list(
                "id", flat=True
            )
        )
        if not matches:
            raise ToolInputError(f"Nobody in the workspace is named '{reference}'.")
        ids.extend(matches)
    return list(dict.fromkeys(ids))


def _aware(ctx: ToolContext, value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is not None:
        return value
    try:
        tz = ZoneInfo(ctx.timezone) if ctx.timezone else timezone.utc
    except Exception:
        tz = timezone.utc
    return value.replace(tzinfo=tz)


UserReferences = Annotated[
    list[int | str] | None,
    Field(
        max_length=MAX_USER_REFERENCES,
        description="User IDs, 0 for yourself, or part of a name.",
    ),
]


@tool_execution
def search_row_comments(
    ctx: ToolContext,
    database_id: Annotated[int, Field(description="The ID of the database to search.")],
    table_ids: Annotated[
        list[int] | None,
        Field(
            max_length=MAX_SEARCH_TABLES,
            description="Tables of the database to search. All the tables where you "
            "can read the comments and the rows when omitted.",
        ),
    ] = None,
    mentioned_users: Annotated[
        UserReferences,
        Field(description="Only comments that mention one of these users."),
    ] = None,
    authors: Annotated[
        UserReferences, Field(description="Only comments written by one of these.")
    ] = None,
    created_after: Annotated[
        datetime | None,
        Field(description="Only comments posted at or after this moment."),
    ] = None,
    created_before: Annotated[
        datetime | None,
        Field(description="Only comments posted before this moment."),
    ] = None,
    page: Annotated[int, Field(ge=1, le=100, description="Page number.")] = 1,
    size: Annotated[
        int, Field(ge=1, le=100, description="Maximum number of comments.")
    ] = 20,
) -> dict[str, Any]:
    """
    Search the row comments of a database, newest first. The filters all have to
    match. "Comments that mention me" is `mentioned_users` set to `[0]`. A page can
    hold fewer comments than `size` while `has_more` is true.
    """

    database = get_database(ctx, database_id)
    visible = TableHandler().list_workspace_tables(ctx.user, ctx.workspace)
    visible = visible.filter(database=database)

    if table_ids:
        by_id = {table.id: table for table in visible.filter(id__in=table_ids)}
        missing = set(table_ids) - by_id.keys()
        if missing:
            raise Table.DoesNotExist(f"Tables {sorted(missing)} do not exist.")
        tables = [by_id[table_id] for table_id in dict.fromkeys(table_ids)]
    else:
        tables = permitted_tables(ctx, list(visible), ReadRowCommentsOperationType.type)
        tables = permitted_tables(ctx, tables, ListRowsDatabaseTableOperationType.type)
        if len(tables) > MAX_SEARCH_TABLES:
            raise ToolInputError(
                f"The database has {len(tables)} tables to search, at most "
                f"{MAX_SEARCH_TABLES} can be searched at once.",
                hint="Give table_ids to search some of the tables.",
            )

    comments, has_more = RowCommentHandler.search_comments(
        ctx.user,
        ctx.workspace,
        tables,
        mentioned_user_ids=_resolve_user_references(ctx, mentioned_users),
        author_ids=_resolve_user_references(ctx, authors),
        created_after=_aware(ctx, created_after),
        created_before=_aware(ctx, created_before),
        limit=size,
        offset=(page - 1) * size,
    )

    mentions_by_comment = _mentions_of(comments)
    can_list_rows = {
        table.id
        for table in permitted_tables(
            ctx, tables, ListRowsDatabaseTableOperationType.type
        )
    }
    row_names: dict[tuple[int, int], str] = {}
    for table in tables:
        row_ids = {c.row_id for c in comments if c.table_id == table.id}
        if table.id in can_list_rows and row_ids:
            model = table.get_model()
            for row in model.objects.filter(id__in=row_ids):
                row_names[(table.id, row.id)] = str(row)

    results = []
    for comment in comments:
        item = _serialize_comment(comment, mentions_by_comment.get(comment.id, []))
        item.update(
            table_id=comment.table_id, table=comment.table.name, row_id=comment.row_id
        )
        name = row_names.get((comment.table_id, comment.row_id))
        if name is not None:
            item["row"] = name
        results.append(item)
    return {"comments": results, "has_more": has_more}


class NewRowComment(BaseModel):
    row_id: int = Field(description="The ID of the row to comment on.")
    text: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=10000),
    ] = Field(description="The comment as plain text. Mentions are not supported.")


def _doc_from_text(text: str) -> dict[str, Any]:
    paragraphs = [
        prosemirror_doc_from_plain_text(line)["content"][0]
        for line in text.splitlines()
        if line.strip()
    ]
    return {"type": "doc", "content": paragraphs}


@tool_execution
def create_row_comments(
    ctx: ToolContext,
    table_id: Annotated[int, Field(description="The ID of the table of the rows.")],
    comments: Annotated[
        list[NewRowComment],
        Field(
            max_length=MAX_COMMENTS_PER_CALL,
            description="The comments to post, each on a row of the table.",
        ),
    ],
) -> dict[str, Any]:
    """
    Post plain text comments on rows of a table. Mentions are not supported. Every
    comment is independent, failed ones are reported in `errors`.
    """

    if not comments:
        raise ToolInputError("comments must hold at least one comment.")

    table = get_table(ctx, table_id, CreateRowCommentOperationType.type)
    created, errors = [], []
    for index, item in enumerate(comments):
        try:
            with transaction.atomic():
                comment = CreateRowCommentActionType.do(
                    ctx.user, table.id, item.row_id, _doc_from_text(item.text)
                )
        except Exception as exc:
            raise_if_permission_denied(exc)
            errors.append(
                {
                    "index": index,
                    "row_id": item.row_id,
                    "error": item_error_message(exc),
                }
            )
        else:
            created.append(
                {
                    "id": comment.id,
                    "row_id": comment.row_id,
                    "text": row_comment_to_plain_text(comment.message),
                }
            )
    return {"created_comments": created, "errors": errors}


CommentId = Annotated[int, Field(ge=1, description="The ID of the comment.")]


@tool_execution
def update_row_comment(
    ctx: ToolContext,
    table_id: Annotated[int, Field(description="The ID of the table of the row.")],
    comment_id: CommentId,
    text: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=10000),
        Field(description="The new text of the comment, as plain text."),
    ],
) -> dict[str, Any]:
    """
    Replace the text of a row comment. Only the author of a comment can change it.
    Mentions are not supported and the ones of the comment are dropped.
    """

    table = get_table(ctx, table_id, UpdateRowCommentOperationType.type)
    with transaction.atomic():
        comment = UpdateRowCommentActionType.do(
            ctx.user, table.id, comment_id, _doc_from_text(text)
        )
    return {
        "id": comment.id,
        "row_id": comment.row_id,
        "text": row_comment_to_plain_text(comment.message),
    }


@tool_execution
def delete_row_comment(
    ctx: ToolContext,
    table_id: Annotated[int, Field(description="The ID of the table of the row.")],
    comment_id: CommentId,
) -> dict[str, Any]:
    """
    Delete a row comment, which goes to the trash. Only the author of a comment can
    delete it.
    """

    table = get_table(ctx, table_id, DeleteRowCommentOperationType.type)
    with transaction.atomic():
        comment = DeleteRowCommentActionType.do(ctx.user, table.id, comment_id)
    return {"deleted": True, "id": comment.id, "row_id": comment.row_id}
