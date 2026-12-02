from datetime import datetime, timedelta, timezone

import pytest

from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.row_comments import tools
from baserow.contrib.row_comments.handler import RowCommentHandler
from baserow.contrib.row_comments.models import RowComment
from baserow.core.exceptions import PermissionException
from baserow.core.mcp.registries import mcp_tool_registry
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import ToolInputError

from .helpers import doc, setup


def context(user, workspace, **kwargs):
    return ToolContext(user=user, workspace=workspace, **kwargs)


@pytest.mark.django_db
def test_mcp_tools_are_registered():
    list_tool = mcp_tool_registry.get("list_row_comments")
    assert list_tool.read_only is True
    assert list_tool.title == "List row comments"
    assert mcp_tool_registry.get("search_row_comments").read_only is True
    create_tool = mcp_tool_registry.get("create_row_comments")
    assert create_tool.read_only is False
    assert not create_tool.destructive
    for name in ("list_row_comments", "search_row_comments", "create_row_comments"):
        assert mcp_tool_registry.get(name).input_schema


@pytest.mark.django_db
def test_list_row_comments(data_fixture):
    author, member, _, workspace, table, row = setup(data_fixture)
    first = RowCommentHandler.create_comment(
        author, table.id, row.id, doc("one", [member.id])
    )
    second = RowCommentHandler.create_comment(author, table.id, row.id, doc("two"))
    RowCommentHandler.delete_comment(author, table.id, second.id)
    RowCommentHandler.create_comment(author, table.id, row.id, doc("three"))

    result = tools.list_row_comments(context(author, workspace), table.id, row.id)
    assert result["count"] == 2
    assert [c["text"] for c in result["comments"]] == ["three", "one@x"]
    oldest = result["comments"][1]
    assert oldest["id"] == first.id
    assert oldest["user_name"] == "Author"
    assert oldest["mentions"] == [{"id": member.id, "name": "Member"}]
    assert oldest["edited"] is False

    page_two = tools.list_row_comments(
        context(author, workspace), table.id, row.id, page=2, size=1
    )
    assert [c["id"] for c in page_two["comments"]] == [first.id]


@pytest.mark.django_db
def test_list_row_comments_other_workspace_table(data_fixture):
    from baserow.contrib.database.table.models import Table

    author, _, _, workspace, table, row = setup(data_fixture)
    foreign = data_fixture.create_database_table()
    with pytest.raises(Table.DoesNotExist):
        tools.list_row_comments(context(author, workspace), foreign.id, 1)


@pytest.mark.django_db
def test_create_row_comments(data_fixture):
    author, _, _, workspace, table, row = setup(data_fixture)
    ctx = context(author, workspace)

    result = tools.create_row_comments(
        ctx,
        table.id,
        [
            tools.NewRowComment(row_id=row.id, text="  line one\n\n line two  "),
            tools.NewRowComment(row_id=9999, text="nowhere"),
        ],
    )
    assert len(result["created_comments"]) == 1
    created = result["created_comments"][0]
    assert created["text"] == "line one\n line two"
    assert [e["index"] for e in result["errors"]] == [1]
    assert result["errors"][0]["row_id"] == 9999

    comment = RowComment.objects.get(id=created["id"])
    assert [p["content"][0]["text"] for p in comment.message["content"]] == [
        "line one",
        " line two",
    ]
    assert comment.mentions.count() == 0
    assert comment.user == author

    with pytest.raises(ToolInputError, match="at least one comment"):
        tools.create_row_comments(ctx, table.id, [])


@pytest.mark.django_db
def test_create_row_comments_permission_aborts(data_fixture, monkeypatch):
    from baserow.contrib.database.table.models import Table
    from baserow.core.exceptions import PermissionDenied

    author, _, _, workspace, table, row = setup(data_fixture)
    stranger = data_fixture.create_user()
    with pytest.raises(Table.DoesNotExist):
        tools.create_row_comments(
            context(stranger, workspace),
            table.id,
            [tools.NewRowComment(row_id=row.id, text="hi")],
        )

    def deny(*args, **kwargs):
        raise PermissionDenied()

    monkeypatch.setattr(tools.CreateRowCommentActionType, "do", deny)
    with pytest.raises(PermissionException):
        tools.create_row_comments(
            context(author, workspace),
            table.id,
            [tools.NewRowComment(row_id=row.id, text="hi")],
        )
    assert RowComment.objects.count() == 0


@pytest.mark.django_db
def test_create_row_comments_notifies(data_fixture):
    from baserow.core.notifications.models import NotificationRecipient

    author, member, _, workspace, table, row = setup(data_fixture)
    RowCommentHandler.update_row_comments_notification_mode(
        member, table.id, row.id, "all"
    )
    tools.create_row_comments(
        context(author, workspace),
        table.id,
        [tools.NewRowComment(row_id=row.id, text="ping")],
    )
    assert NotificationRecipient.objects.filter(
        notification__type="row_comment", recipient=member
    ).exists()


@pytest.mark.django_db
def test_search_row_comments(data_fixture):
    author, member, other, workspace, table, row = setup(data_fixture)
    table2 = data_fixture.create_database_table(database=table.database, name="Second")
    row2 = RowHandler().create_row(author, table2, values={})
    base = datetime(2024, 1, 1, tzinfo=timezone.utc)
    a = RowCommentHandler.create_comment(
        author, table.id, row.id, doc("a", [member.id])
    )
    b = RowCommentHandler.create_comment(member, table2.id, row2.id, doc("b"))
    for index, comment in enumerate((a, b)):
        RowComment.objects.filter(id=comment.id).update(
            created_on=base + timedelta(days=index)
        )
    ctx = context(author, workspace)

    result = tools.search_row_comments(ctx, table.database_id)
    assert [c["id"] for c in result["comments"]] == [b.id, a.id]
    assert result["has_more"] is False
    first = result["comments"][1]
    assert first["table"] == "Tasks" and first["row"] == "First row"
    assert first["table_id"] == table.id and first["row_id"] == row.id

    only_table = tools.search_row_comments(
        ctx, table.database_id, table_ids=[table2.id]
    )
    assert [c["id"] for c in only_table["comments"]] == [b.id]

    # 0 is the acting user, a string is a name fragment.
    assert [
        c["id"]
        for c in tools.search_row_comments(ctx, table.database_id, authors=[0])[
            "comments"
        ]
    ] == [a.id]
    assert [
        c["id"]
        for c in tools.search_row_comments(
            ctx, table.database_id, mentioned_users=["memb"]
        )["comments"]
    ] == [a.id]
    assert [
        c["id"]
        for c in tools.search_row_comments(
            context(member, workspace), table.database_id, authors=[0]
        )["comments"]
    ] == [b.id]

    # Naive datetimes use the timezone of the context.
    cut = datetime(2024, 1, 2)
    result = tools.search_row_comments(ctx, table.database_id, created_after=cut)
    assert [c["id"] for c in result["comments"]] == [b.id]
    result = tools.search_row_comments(
        context(author, workspace, timezone="Asia/Tokyo"),
        table.database_id,
        created_after=cut,
    )
    assert [c["id"] for c in result["comments"]] == [b.id]
    result = tools.search_row_comments(
        context(author, workspace, timezone="Asia/Tokyo"),
        table.database_id,
        created_before=datetime(2024, 1, 2, 9),
    )
    assert [c["id"] for c in result["comments"]] == [a.id]

    page = tools.search_row_comments(ctx, table.database_id, size=1)
    assert page["has_more"] is True and len(page["comments"]) == 1


@pytest.mark.django_db
def test_search_row_comments_errors(data_fixture):
    from baserow.contrib.database.table.models import Table

    author, _, _, workspace, table, _ = setup(data_fixture)
    ctx = context(author, workspace)
    with pytest.raises(ToolInputError, match="Nobody in the workspace is named"):
        tools.search_row_comments(ctx, table.database_id, authors=["zzzz"])
    with pytest.raises(Table.DoesNotExist):
        tools.search_row_comments(ctx, table.database_id, table_ids=[999999])
    other_table = data_fixture.create_database_table()
    with pytest.raises(Table.DoesNotExist):
        tools.search_row_comments(ctx, table.database_id, table_ids=[other_table.id])


@pytest.mark.django_db
def test_search_row_comments_too_many_tables(data_fixture, monkeypatch):
    author, _, _, workspace, table, _ = setup(data_fixture)
    monkeypatch.setattr(tools, "MAX_SEARCH_TABLES", 1)
    data_fixture.create_database_table(database=table.database)
    with pytest.raises(ToolInputError) as error:
        tools.search_row_comments(context(author, workspace), table.database_id)
    assert "table_ids" in error.value.hint


@pytest.mark.django_db
def test_update_and_delete_row_comment_tools_are_registered():
    update_tool = mcp_tool_registry.get("update_row_comment")
    assert update_tool.read_only is False and update_tool.destructive is True
    assert update_tool.group == "database_edit"
    delete_tool = mcp_tool_registry.get("delete_row_comment")
    assert delete_tool.read_only is False and delete_tool.destructive is True
    assert delete_tool.group == "database_delete"
    for name in ("update_row_comment", "delete_row_comment"):
        assert mcp_tool_registry.get(name).input_schema
        assert mcp_tool_registry.get(name).title


@pytest.mark.django_db
def test_update_row_comment(data_fixture):
    author, member, _, workspace, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(
        author, table.id, row.id, doc("before", [member.id])
    )

    result = tools.update_row_comment(
        context(author, workspace), table.id, comment.id, "after\nsecond line"
    )
    assert result["id"] == comment.id and result["row_id"] == row.id
    assert result["text"] == "after\nsecond line"
    comment.refresh_from_db()
    assert comment.updated_on > comment.created_on

    listed = tools.list_row_comments(context(author, workspace), table.id, row.id)
    assert listed["comments"][0]["text"] == "after\nsecond line"
    assert listed["comments"][0]["edited"] is True


@pytest.mark.django_db
def test_update_row_comment_only_by_its_author(data_fixture):
    from baserow.contrib.row_comments.exceptions import (
        UserNotRowCommentAuthorException,
    )

    author, member, _, workspace, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(author, table.id, row.id, doc("mine"))

    with pytest.raises(UserNotRowCommentAuthorException):
        tools.update_row_comment(context(member, workspace), table.id, comment.id, "x")
    with pytest.raises(UserNotRowCommentAuthorException):
        tools.delete_row_comment(context(member, workspace), table.id, comment.id)
    assert RowComment.objects.filter(id=comment.id).exists()


@pytest.mark.django_db
def test_delete_row_comment_goes_to_the_trash(data_fixture):
    author, _, _, workspace, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(author, table.id, row.id, doc("bye"))

    result = tools.delete_row_comment(context(author, workspace), table.id, comment.id)
    assert result == {"deleted": True, "id": comment.id, "row_id": row.id}
    assert RowComment.objects.filter(id=comment.id).count() == 0
    assert RowComment.objects_and_trash.get(id=comment.id).trashed is True
    assert (
        tools.list_row_comments(context(author, workspace), table.id, row.id)["count"]
        == 0
    )


@pytest.mark.django_db
def test_update_and_delete_row_comment_in_another_workspace(data_fixture):
    author, _, _, workspace, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(author, table.id, row.id, doc("a"))
    outsider = data_fixture.create_user()
    other_workspace = data_fixture.create_workspace(user=outsider)

    with pytest.raises(Exception):
        tools.update_row_comment(
            context(outsider, other_workspace), table.id, comment.id, "x"
        )
    with pytest.raises(Exception):
        tools.delete_row_comment(
            context(outsider, other_workspace), table.id, comment.id
        )
    assert RowComment.objects.filter(id=comment.id).exists()
