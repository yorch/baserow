from datetime import datetime, timedelta, timezone

import pytest

from baserow.contrib.database.rows.exceptions import RowDoesNotExist
from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.database.views.registries import view_ownership_type_registry
from baserow.contrib.row_comments.constants import RowCommentsNotificationModes
from baserow.contrib.row_comments.exceptions import (
    InvalidRowCommentException,
    InvalidRowCommentMentionException,
    InvalidRowCommentsNotificationModeException,
    RowCommentDoesNotExist,
    UserNotRowCommentAuthorException,
)
from baserow.contrib.row_comments.handler import (
    RowCommentHandler,
    row_comment_to_plain_text,
)
from baserow.contrib.row_comments.models import RowComment, RowCommentsNotificationMode
from baserow.core.exceptions import PermissionException
from baserow.core.models import WorkspaceUser
from baserow.core.trash.handler import TrashHandler

from .helpers import doc, setup


@pytest.mark.django_db
def test_create_comment(data_fixture):
    author, member, _, _, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(
        author, table.id, row.id, doc("Hi ", [member.id])
    )
    assert comment.user == author
    assert comment.row_id == row.id
    assert [u.id for u in comment.mentions.all()] == [member.id]


@pytest.mark.django_db
def test_create_comment_invalid_document(data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    with pytest.raises(InvalidRowCommentException):
        RowCommentHandler.create_comment(author, table.id, row.id, {"type": "nope"})
    with pytest.raises(InvalidRowCommentException):
        RowCommentHandler.create_comment(author, table.id, row.id, "text")


@pytest.mark.django_db
def test_create_comment_malformed_mention(data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    bad = {
        "type": "doc",
        "content": [
            {
                "type": "paragraph",
                "content": [{"type": "mention", "attrs": {"id": "abc", "label": "x"}}],
            }
        ],
    }
    with pytest.raises(InvalidRowCommentMentionException):
        RowCommentHandler.create_comment(author, table.id, row.id, bad)


@pytest.mark.django_db
def test_mention_of_user_outside_workspace_is_dropped(data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    stranger = data_fixture.create_user()
    comment = RowCommentHandler.create_comment(
        author, table.id, row.id, doc("x", [stranger.id])
    )
    assert comment.mentions.count() == 0


@pytest.mark.django_db
def test_create_comment_unknown_row_and_non_member(data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    with pytest.raises(RowDoesNotExist):
        RowCommentHandler.create_comment(author, table.id, 9999, doc())
    stranger = data_fixture.create_user()
    with pytest.raises(PermissionException):
        RowCommentHandler.create_comment(stranger, table.id, row.id, doc())


@pytest.mark.django_db
def test_get_comments_newest_first_includes_trash(data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    first = RowCommentHandler.create_comment(author, table.id, row.id, doc("1"))
    second = RowCommentHandler.create_comment(author, table.id, row.id, doc("2"))
    RowCommentHandler.delete_comment(author, table.id, first.id)

    listed = list(RowCommentHandler.get_comments(author, table.id, row.id))
    assert [c.id for c in listed] == [second.id, first.id]
    assert listed[1].trashed is True
    listed = list(
        RowCommentHandler.get_comments(author, table.id, row.id, include_trash=False)
    )
    assert [c.id for c in listed] == [second.id]


@pytest.mark.django_db
def test_get_comment_by_id(data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(author, table.id, row.id, doc())
    assert RowCommentHandler.get_comment_by_id(author, table.id, comment.id) == comment
    with pytest.raises(RowCommentDoesNotExist):
        RowCommentHandler.get_comment_by_id(author, table.id, 9999)
    RowCommentHandler.delete_comment(author, table.id, comment.id)
    with pytest.raises(RowCommentDoesNotExist):
        RowCommentHandler.get_comment_by_id(author, table.id, comment.id)


@pytest.mark.django_db
def test_update_comment_only_by_author_even_for_admin(data_fixture):
    author, member, _, _, table, row = setup(data_fixture)
    assert WorkspaceUser.objects.get(user=author).permissions == "ADMIN"
    comment = RowCommentHandler.create_comment(member, table.id, row.id, doc("a"))

    with pytest.raises(UserNotRowCommentAuthorException):
        RowCommentHandler.update_comment(author, table.id, comment.id, doc("b"))
    with pytest.raises(UserNotRowCommentAuthorException):
        RowCommentHandler.delete_comment(author, table.id, comment.id)

    updated = RowCommentHandler.update_comment(member, table.id, comment.id, doc("b"))
    assert updated.message == doc("b")
    assert updated.updated_on > updated.created_on


@pytest.mark.django_db
def test_update_comment_replaces_mentions(data_fixture):
    author, member, other, _, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(
        author, table.id, row.id, doc("a", [member.id])
    )
    RowCommentHandler.update_comment(author, table.id, comment.id, doc("b", [other.id]))
    assert [u.id for u in comment.mentions.all()] == [other.id]


@pytest.mark.django_db
def test_comment_on_trashed_row_is_not_found(data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(author, table.id, row.id, doc())
    RowHandler().delete_row_by_id(author, table, row.id)
    with pytest.raises(RowCommentDoesNotExist):
        RowCommentHandler.update_comment(author, table.id, comment.id, doc("x"))
    with pytest.raises(RowCommentDoesNotExist):
        RowCommentHandler.delete_comment(author, table.id, comment.id)


@pytest.mark.django_db
def test_delete_keeps_updated_on_and_restore(data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(author, table.id, row.id, doc())
    updated_on = RowComment.objects.get(id=comment.id).updated_on
    RowCommentHandler.delete_comment(author, table.id, comment.id)
    trashed = RowComment.objects_and_trash.get(id=comment.id)
    assert trashed.trashed and trashed.updated_on == updated_on

    TrashHandler.restore_item(author, "row_comment", comment.id)
    restored = RowComment.objects.get(id=comment.id)
    assert restored.updated_on == updated_on


@pytest.mark.django_db
def test_notification_mode(data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    with pytest.raises(InvalidRowCommentsNotificationModeException):
        RowCommentHandler.update_row_comments_notification_mode(
            author, table.id, row.id, "nope"
        )
    RowCommentHandler.update_row_comments_notification_mode(
        author, table.id, row.id, "mentions"
    )
    assert RowCommentsNotificationMode.objects.get(user=author).mode == "mentions"
    RowCommentHandler.update_row_comments_notification_mode(
        author, table.id, row.id, "all"
    )
    assert RowCommentsNotificationMode.objects.get(user=author).mode == "all"
    with pytest.raises(RowDoesNotExist):
        RowCommentHandler.update_row_comments_notification_mode(
            author, table.id, 9999, "all"
        )


@pytest.mark.django_db
def test_first_comment_subscribes_author_once(data_fixture):
    author, member, _, _, table, row = setup(data_fixture)
    RowCommentHandler.update_row_comments_notification_mode(
        member, table.id, row.id, "mentions"
    )
    RowCommentHandler.create_comment(author, table.id, row.id, doc())
    RowCommentHandler.create_comment(member, table.id, row.id, doc())
    modes = dict(
        RowCommentsNotificationMode.objects.values_list("user__first_name", "mode")
    )
    assert modes == {"Author": "all", "Member": "mentions"}


@pytest.mark.django_db
def test_users_to_notify(data_fixture):
    author, member, other, _, table, row = setup(data_fixture)
    stranger = data_fixture.create_user()
    for user in (author, member, other, stranger):
        RowCommentsNotificationMode.objects.create(
            table=table, row_id=row.id, user=user, mode="all"
        )
    comment = RowComment.objects.create(
        table=table, row_id=row.id, user=author, message=doc()
    )
    users = RowCommentHandler.get_users_to_notify_for_comment(
        comment, exclude_ids=[member.id]
    )
    assert [u.id for u in users] == [other.id]


@pytest.mark.django_db
def test_users_to_notify_uses_view_ownership_hook(data_fixture, monkeypatch):
    author, member, other, _, table, row = setup(data_fixture)
    for user in (member, other):
        RowCommentsNotificationMode.objects.create(
            table=table, row_id=row.id, user=user, mode="all"
        )
    comment = RowComment.objects.create(
        table=table, row_id=row.id, user=author, message=doc()
    )
    monkeypatch.setattr(
        "baserow.contrib.row_comments.handler.CoreHandler."
        "check_permission_for_multiple_actors",
        lambda self, actors, *a, **kw: [],
    )
    ownership = view_ownership_type_registry.get("collaborative")
    monkeypatch.setattr(
        type(ownership),
        "get_users_to_notify_for_row_comment",
        lambda self, table, row_id, users: [u for u in users if u.id == other.id],
    )
    assert [
        u.id for u in RowCommentHandler.get_users_to_notify_for_comment(comment)
    ] == [other.id]


@pytest.mark.django_db
def test_search_comments(data_fixture):
    author, member, other, workspace, table, row = setup(data_fixture)
    table2 = data_fixture.create_database_table(database=table.database)
    row2 = RowHandler().create_row(author, table2, values={})

    first = RowCommentHandler.create_comment(
        author, table.id, row.id, doc("a", [member.id])
    )
    second = RowCommentHandler.create_comment(member, table2.id, row2.id, doc("b"))
    third = RowCommentHandler.create_comment(
        author, table.id, row.id, doc("c", [member.id, other.id])
    )
    # Pin the creation times so that ordering and the date filters are exact.
    base = datetime(2024, 1, 1, tzinfo=timezone.utc)
    for index, comment in enumerate((first, second, third)):
        RowComment.objects.filter(id=comment.id).update(
            created_on=base + timedelta(days=index)
        )

    def search(**kwargs):
        return RowCommentHandler.search_comments(
            author, workspace, [table, table2], **kwargs
        )

    comments, has_more = search()
    assert [c.id for c in comments] == [third.id, second.id, first.id]
    assert has_more is False

    comments, has_more = search(limit=2)
    assert [c.id for c in comments] == [third.id, second.id]
    assert has_more is True
    comments, has_more = search(limit=2, offset=2)
    assert [c.id for c in comments] == [first.id]
    assert has_more is False

    assert [c.id for c in search(mentioned_user_ids=[other.id])[0]] == [third.id]
    assert [c.id for c in search(mentioned_user_ids=[member.id])[0]] == [
        third.id,
        first.id,
    ]
    assert [c.id for c in search(author_ids=[member.id])[0]] == [second.id]
    assert [c.id for c in search(created_after=base + timedelta(days=1))[0]] == [
        third.id,
        second.id,
    ]
    assert [c.id for c in search(created_before=base + timedelta(days=1))[0]] == [
        first.id
    ]
    assert [
        c.id
        for c in search(
            created_after=base,
            created_before=base + timedelta(days=2),
            author_ids=[author.id],
        )[0]
    ] == [first.id]
    # The mentions are loaded, identities included.
    assert {u.id for u in comments[0].mentions.all()} == {member.id}


@pytest.mark.django_db
def test_search_comments_skips_trashed_rows_after_paging(data_fixture):
    author, _, _, workspace, table, row = setup(data_fixture)
    row2 = RowHandler().create_row(author, table, values={})
    RowCommentHandler.create_comment(author, table.id, row.id, doc("a"))
    on_row2 = RowCommentHandler.create_comment(author, table.id, row2.id, doc("b"))
    RowHandler().delete_row_by_id(author, table, row.id)

    comments, has_more = RowCommentHandler.search_comments(
        author, workspace, [table], limit=1
    )
    assert [c.id for c in comments] == [on_row2.id]
    assert has_more is True
    comments, has_more = RowCommentHandler.search_comments(
        author, workspace, [table], limit=1, offset=1
    )
    assert comments == []


@pytest.mark.django_db
def test_search_comments_permission_denied(data_fixture):
    author, _, _, workspace, table, _ = setup(data_fixture)
    stranger = data_fixture.create_user()
    with pytest.raises(PermissionException):
        RowCommentHandler.search_comments(stranger, workspace, [table])


def test_row_comment_to_plain_text():
    message = {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "one"}]},
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "two "},
                    {"type": "mention", "attrs": {"id": 1, "label": "Bob"}},
                ],
            },
        ],
    }
    assert row_comment_to_plain_text(message) == "one\ntwo @Bob"
    assert row_comment_to_plain_text(None) == ""


@pytest.mark.django_db
def test_notification_mode_values():
    assert RowCommentsNotificationModes.MODE_ALL_COMMENTS == "all"
