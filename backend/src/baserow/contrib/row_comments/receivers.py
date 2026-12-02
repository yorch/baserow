from django.db import transaction
from django.dispatch import receiver

from baserow.ws.registries import page_registry
from baserow.ws.tasks import broadcast_to_users

from .api.serializers import RowCommentSerializer
from .handler import RowCommentHandler
from .notification_types import (
    RowCommentMentionNotificationType,
    RowCommentNotificationType,
)
from .signals import (
    row_comment_created,
    row_comment_deleted,
    row_comment_restored,
    row_comment_updated,
    row_comments_notification_mode_updated,
)

# Notifications


@receiver(row_comment_created)
def notify_on_row_comment_created(sender, row_comment, row, user, mentions, **kwargs):
    mentioned_ids = {mentioned.id for mentioned in mentions}
    RowCommentMentionNotificationType.notify(row_comment, row, user, mentions)

    subscribers = RowCommentHandler.get_users_to_notify_for_comment(
        row_comment, exclude_ids=mentioned_ids
    )
    RowCommentNotificationType.notify(row_comment, row, user, subscribers)

    RowCommentHandler.subscribe_author_if_needed(row_comment)


@receiver(row_comment_updated)
def notify_on_row_comment_updated(sender, row_comment, row, user, mentions, **kwargs):
    # `mentions` only holds the users mentioned for the first time.
    RowCommentMentionNotificationType.notify(row_comment, row, user, mentions)


# Websocket events


def _broadcast_comment(event_type, row_comment, user):
    payload = {
        "type": event_type,
        "row_comment": RowCommentSerializer(row_comment).data,
    }
    table_id = row_comment.table_id
    ignore_web_socket_id = getattr(user, "web_socket_id", None)
    transaction.on_commit(
        lambda: page_registry.get("table").broadcast(
            payload, ignore_web_socket_id, table_id=table_id
        )
    )


@receiver(row_comment_created)
def broadcast_row_comment_created(sender, row_comment, user, **kwargs):
    _broadcast_comment("row_comment_created", row_comment, user)


@receiver(row_comment_updated)
def broadcast_row_comment_updated(sender, row_comment, user, **kwargs):
    _broadcast_comment("row_comment_updated", row_comment, user)


@receiver(row_comment_deleted)
def broadcast_row_comment_deleted(sender, row_comment, user, **kwargs):
    _broadcast_comment("row_comment_deleted", row_comment, user)


@receiver(row_comment_restored)
def broadcast_row_comment_restored(sender, row_comment, user, **kwargs):
    _broadcast_comment("row_comment_restored", row_comment, user)


@receiver(row_comments_notification_mode_updated)
def broadcast_notification_mode_updated(
    sender, user, table, row_id, mode, include_user_in_signal=False, **kwargs
):
    payload = {
        "type": "row_comments_notification_mode_updated",
        "table_id": table.id,
        "row_id": row_id,
        "mode": mode,
    }
    ignore_web_socket_id = (
        None if include_user_in_signal else getattr(user, "web_socket_id", None)
    )
    transaction.on_commit(
        lambda: broadcast_to_users.delay([user.id], payload, ignore_web_socket_id)
    )
