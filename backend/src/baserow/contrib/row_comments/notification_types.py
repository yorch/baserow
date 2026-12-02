from typing import Any, Dict, Iterable

from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext as _

from baserow.core.notifications.handler import NotificationHandler
from baserow.core.notifications.registries import (
    EmailNotificationTypeMixin,
    NotificationType,
)

from .handler import row_comment_to_plain_text
from .models import RowComment


def _sender_name(notification) -> str:
    return (
        notification.sender.first_name if notification.sender else _("An unknown user")
    )


class _RowCommentNotificationType(EmailNotificationTypeMixin, NotificationType):
    has_web_frontend_route = True

    @classmethod
    def _title_values(cls, notification) -> Dict[str, Any]:
        return {
            "user": _sender_name(notification),
            "row_name": notification.data.get("row_name", notification.data["row_id"]),
            "table_name": notification.data["table_name"],
        }

    @classmethod
    def get_notification_description_for_email(cls, notification, context):
        return row_comment_to_plain_text(notification.data.get("message"))

    @classmethod
    def notification_data(cls, comment: RowComment, row) -> Dict[str, Any]:
        table = comment.table
        database = table.database
        return {
            "database_id": database.id,
            "database_name": database.name,
            "table_id": table.id,
            "table_name": table.name,
            "row_id": comment.row_id,
            "row_name": str(row),
            "comment_id": comment.id,
            "message": comment.message,
        }

    @classmethod
    def notify(
        cls,
        comment: RowComment,
        row,
        sender: AbstractUser,
        recipients: Iterable[AbstractUser],
    ):
        recipients = list(recipients)
        if not recipients:
            return []
        return NotificationHandler.create_direct_notification_for_users(
            cls.type,
            recipients,
            sender=sender,
            data=cls.notification_data(comment, row),
            workspace=comment.table.database.workspace,
        )


class RowCommentMentionNotificationType(_RowCommentNotificationType):
    type = "row_comment_mention"

    @classmethod
    def get_notification_title_for_email(cls, notification, context):
        return _(
            "%(user)s tagged you in a comment on row %(row_name)s of %(table_name)s."
        ) % cls._title_values(notification)


class RowCommentNotificationType(_RowCommentNotificationType):
    type = "row_comment"

    @classmethod
    def get_notification_title_for_email(cls, notification, context):
        return _(
            "%(user)s commented on row %(row_name)s of %(table_name)s."
        ) % cls._title_values(notification)
