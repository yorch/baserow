from unittest.mock import patch

from django.db import transaction

import pytest

from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.database.table.models import Table
from baserow.contrib.row_comments.actions import (
    CreateRowCommentActionType,
    DeleteRowCommentActionType,
    UpdateRowCommentActionType,
)
from baserow.contrib.row_comments.handler import RowCommentHandler
from baserow.contrib.row_comments.models import RowComment, RowCommentsNotificationMode
from baserow.contrib.row_comments.notification_types import (
    RowCommentMentionNotificationType,
    RowCommentNotificationType,
)
from baserow.contrib.row_comments.row_metadata_types import (
    RowCommentCountMetadataType,
    RowCommentsNotificationModeMetadataType,
)
from baserow.core.action.registries import (
    UndoableActionTypeMixin,
    action_type_registry,
)
from baserow.core.notifications.models import Notification, NotificationRecipient
from baserow.core.notifications.registries import notification_type_registry
from baserow.core.registries import operation_type_registry
from baserow.core.trash.handler import TrashHandler
from baserow.core.trash.registries import trash_item_type_registry

from .helpers import doc, setup


def recipients_of(notification_type):
    return sorted(
        NotificationRecipient.objects.filter(
            notification__type=notification_type
        ).values_list("recipient__first_name", flat=True)
    )


@pytest.mark.django_db
def test_registrations():
    for name in ("create_row_comment", "update_row_comment", "delete_row_comment"):
        action_type = action_type_registry.get(name)
        assert not isinstance(action_type, UndoableActionTypeMixin)
    for name in (
        "database.table.list_comments",
        "database.table.create_comment",
        "database.table.update_comment",
        "database.table.delete_comment",
        "database.table.restore_comment",
        "database.table.view.list_comments",
    ):
        assert operation_type_registry.get(name)
    assert notification_type_registry.get("row_comment")
    assert notification_type_registry.get("row_comment_mention")
    assert trash_item_type_registry.get("row_comment")


@pytest.mark.django_db
def test_mention_and_subscriber_notifications(data_fixture):
    author, member, other, _, table, row = setup(data_fixture)
    RowCommentHandler.update_row_comments_notification_mode(
        other, table.id, row.id, "all"
    )
    RowCommentHandler.update_row_comments_notification_mode(
        member, table.id, row.id, "all"
    )

    RowCommentHandler.create_comment(author, table.id, row.id, doc("Hi ", [member.id]))

    # The mentioned subscriber only gets the mention, the other subscriber the
    # general notification and the author none.
    assert recipients_of("row_comment_mention") == ["Member"]
    assert recipients_of("row_comment") == ["Other"]

    notification = Notification.objects.get(type="row_comment_mention")
    assert notification.sender == author
    assert notification.data["row_name"] == "First row"
    assert notification.data["table_name"] == "Tasks"
    assert notification.data["row_id"] == row.id
    assert notification.data["table_id"] == table.id
    assert notification.data["message"]["type"] == "doc"
    assert {
        "database_id",
        "database_name",
        "comment_id",
    } <= notification.data.keys()


@pytest.mark.django_db
def test_update_only_notifies_new_mentions(data_fixture):
    author, member, other, _, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(
        author, table.id, row.id, doc("a", [member.id])
    )
    assert recipients_of("row_comment_mention") == ["Member"]

    RowCommentHandler.update_comment(
        author, table.id, comment.id, doc("b", [member.id, other.id])
    )
    assert recipients_of("row_comment_mention") == ["Member", "Other"]

    # Removing a mention notifies nobody.
    RowCommentHandler.update_comment(author, table.id, comment.id, doc("c"))
    assert recipients_of("row_comment_mention") == ["Member", "Other"]


@pytest.mark.django_db
def test_email_title_and_description(data_fixture):
    author, member, _, _, table, row = setup(data_fixture)
    RowCommentHandler.create_comment(author, table.id, row.id, doc("Look", [member.id]))
    RowCommentHandler.update_row_comments_notification_mode(
        member, table.id, row.id, "all"
    )
    RowCommentHandler.create_comment(author, table.id, row.id, doc("Again"))

    mention = Notification.objects.get(type="row_comment_mention")
    assert (
        RowCommentMentionNotificationType.get_notification_title_for_email(mention, {})
        == "Author tagged you in a comment on row First row of Tasks."
    )
    assert (
        RowCommentMentionNotificationType.get_notification_description_for_email(
            mention, {}
        )
        == "Look@x"
    )
    posted = Notification.objects.get(type="row_comment")
    assert (
        RowCommentNotificationType.get_notification_title_for_email(posted, {})
        == "Author commented on row First row of Tasks."
    )
    assert RowCommentNotificationType.has_web_frontend_route is True


@pytest.mark.django_db
def test_action_types_send_action_done(data_fixture):
    from baserow.core.action.signals import action_done

    author, _, _, _, table, row = setup(data_fixture)
    received = []

    def listener(sender, action_type, action_params, scope, **kwargs):
        received.append((action_type.type, action_params, scope))

    action_done.connect(listener)
    try:
        comment = CreateRowCommentActionType.do(author, table.id, row.id, doc("a"))
        UpdateRowCommentActionType.do(author, table.id, comment.id, doc("b"))
        DeleteRowCommentActionType.do(author, table.id, comment.id)
    finally:
        action_done.disconnect(listener)

    assert [r[0] for r in received] == [
        "create_row_comment",
        "update_row_comment",
        "delete_row_comment",
    ]
    update = received[1]
    assert update[1]["original_message"] == doc("a")
    assert update[1]["message"] == doc("b")
    assert update[1]["workspace_id"] == table.database.workspace_id
    assert update[2] == f"table{table.id}"
    assert UpdateRowCommentActionType.get_long_description(update[1]).startswith(
        "Comment ("
    )


@pytest.mark.django_db(transaction=True)
@patch("baserow.ws.registries.broadcast_to_channel_group")
@patch("baserow.contrib.row_comments.receivers.broadcast_to_users")
def test_websocket_events(mock_users, mock_group, data_fixture):
    author, member, _, _, table, row = setup(data_fixture)
    author.web_socket_id = "ws-author"

    mock_group.reset_mock()
    with transaction.atomic():
        comment = RowCommentHandler.create_comment(author, table.id, row.id, doc("a"))
    args = mock_group.delay.call_args_list[-1][0]
    assert args[0] == f"table-{table.id}"
    assert args[1]["type"] == "row_comment_created"
    assert args[1]["row_comment"]["id"] == comment.id
    assert args[2] == "ws-author"

    # The author's own session is notified of the mode change on a first comment.
    payload = mock_users.delay.call_args[0]
    assert payload[0] == [author.id]
    assert payload[1] == {
        "type": "row_comments_notification_mode_updated",
        "table_id": table.id,
        "row_id": row.id,
        "mode": "all",
    }
    assert payload[2] is None

    RowCommentHandler.update_comment(author, table.id, comment.id, doc("b"))
    args = mock_group.delay.call_args_list[-1][0]
    assert args[1]["type"] == "row_comment_updated"
    assert args[1]["row_comment"]["edited"] is True

    RowCommentHandler.delete_comment(author, table.id, comment.id)
    args = mock_group.delay.call_args_list[-1][0]
    assert args[1]["type"] == "row_comment_deleted"
    assert args[1]["row_comment"]["trashed"] is True
    assert args[1]["row_comment"]["message"] is None

    TrashHandler.restore_item(author, "row_comment", comment.id)
    args = mock_group.delay.call_args_list[-1][0]
    assert args[1]["type"] == "row_comment_restored"
    assert args[1]["row_comment"]["trashed"] is False

    # An explicit change ignores the websocket of the sender.
    mock_users.reset_mock()
    RowCommentHandler.update_row_comments_notification_mode(
        author, table.id, row.id, "mentions"
    )
    assert mock_users.delay.call_args[0][2] == "ws-author"


@pytest.mark.django_db
def test_trash_restore_permission_and_signal(data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(author, table.id, row.id, doc())
    RowCommentHandler.delete_comment(author, table.id, comment.id)
    trash_type = trash_item_type_registry.get("row_comment")

    trashed = RowComment.objects_and_trash.get(id=comment.id)
    assert trash_type.get_name(trashed) == " "
    assert trash_type.get_owner(trashed) == author
    assert trash_type.get_restore_operation_type() == "database.table.restore_comment"
    assert trash_type.get_restore_operation_context(None, trashed) == table
    assert trash_type.get_parent(trashed).id == row.id

    TrashHandler.restore_item(author, "row_comment", comment.id)
    assert RowComment.objects.filter(id=comment.id).exists()


@pytest.mark.django_db
def test_trash_parent_missing_raises(data_fixture):
    from baserow.core.exceptions import TrashItemDoesNotExist

    author, _, _, _, table, row = setup(data_fixture)
    comment = RowCommentHandler.create_comment(author, table.id, row.id, doc())
    trash_type = trash_item_type_registry.get("row_comment")
    RowHandler().delete_row_by_id(author, table, row.id)
    assert trash_type.get_parent(comment).trashed is True

    model = table.get_model()
    model.objects_and_trash.filter(id=row.id).delete()
    with pytest.raises(TrashItemDoesNotExist):
        trash_type.get_parent(comment)


@pytest.mark.django_db
def test_permanently_deleting_row_removes_comments(data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    row2 = RowHandler().create_row(author, table, values={})
    RowCommentHandler.create_comment(author, table.id, row.id, doc())
    kept = RowCommentHandler.create_comment(author, table.id, row2.id, doc())

    RowHandler().delete_row_by_id(author, table, row.id)
    assert RowComment.objects_and_trash.filter(row_id=row.id).count() == 1

    TrashHandler.empty(author, table.database.workspace.id, table.database.id)
    TrashHandler.permanently_delete_marked_trash()
    assert RowComment.objects_and_trash.filter(row_id=row.id).count() == 0
    assert list(RowComment.objects.all()) == [kept]


@pytest.mark.django_db
def test_table_deletion_cascades(data_fixture):
    author, _, _, _, table, row = setup(data_fixture)
    RowCommentHandler.create_comment(author, table.id, row.id, doc())
    Table.objects.filter(id=table.id).delete()
    assert RowComment.objects_and_trash.count() == 0
    assert RowCommentsNotificationMode.objects.count() == 0


@pytest.mark.django_db
def test_metadata_types(data_fixture):
    author, member, _, _, table, row = setup(data_fixture)
    row2 = RowHandler().create_row(author, table, values={})
    first = RowCommentHandler.create_comment(author, table.id, row.id, doc())
    RowCommentHandler.create_comment(author, table.id, row.id, doc())

    count_type = RowCommentCountMetadataType()
    assert count_type.generate_metadata_for_rows(author, table, [row.id, row2.id]) == {
        row.id: 2
    }
    RowCommentHandler.delete_comment(author, table.id, first.id)
    assert count_type.generate_metadata_for_rows(author, table, [row.id]) == {row.id: 1}

    mode_type = RowCommentsNotificationModeMetadataType()
    # The author was auto subscribed, the member has the default mode.
    assert mode_type.generate_metadata_for_rows(author, table, [row.id, row2.id]) == {
        row.id: "all"
    }
    assert mode_type.generate_metadata_for_rows(member, table, [row.id]) == {}
    from django.contrib.auth.models import AnonymousUser

    assert mode_type.generate_metadata_for_rows(AnonymousUser(), table, [row.id]) == {}
