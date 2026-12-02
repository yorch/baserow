from typing import Any, Dict

from django.conf import settings
from django.utils.translation import gettext as _

from baserow.core.notifications.handler import NotificationHandler
from baserow.core.notifications.helpers import notify_admins_in_workspace
from baserow.core.notifications.registries import (
    EmailNotificationTypeMixin,
    NotificationType,
)


def _data_sync_data(data_sync) -> Dict[str, Any]:
    table = data_sync.table
    return {
        "data_sync_id": data_sync.id,
        "table_name": table.name,
        "table_id": table.id,
        "database_id": table.database_id,
    }


class PeriodicDataSyncDeactivatedNotificationType(
    EmailNotificationTypeMixin, NotificationType
):
    type = "periodic_data_sync_deactivated"
    has_web_frontend_route = True

    @classmethod
    def notify_authorized_user(cls, periodic_interval):
        user = periodic_interval.authorized_user
        if user is None:
            return None
        data_sync = periodic_interval.data_sync
        return NotificationHandler.create_direct_notification_for_users(
            cls.type,
            [user],
            data={
                **_data_sync_data(data_sync),
                "deactivation_reason": periodic_interval.deactivation_reason,
            },
            sender=None,
            workspace=data_sync.table.database.workspace,
        )

    @classmethod
    def get_notification_title_for_email(cls, notification, context):
        return _("%(name)s periodic data sync has been deactivated.") % {
            "name": notification.data["table_name"]
        }

    @classmethod
    def get_notification_description_for_email(cls, notification, context):
        return _(
            "The periodic data sync failed more than %(max_failures)s consecutive "
            "times and was therefore deactivated."
        ) % {
            "max_failures": settings.BASEROW_ENTERPRISE_MAX_PERIODIC_DATA_SYNC_CONSECUTIVE_ERRORS
        }


class TwoWaySyncUpdateFailedNotificationType(
    EmailNotificationTypeMixin, NotificationType
):
    type = "two_way_sync_update_failed"
    has_web_frontend_route = True

    @classmethod
    def notify_admins(cls, data_sync, error: str):
        return notify_admins_in_workspace(
            data_sync.table.database.workspace,
            cls.type,
            {**_data_sync_data(data_sync), "error": error},
        )

    @classmethod
    def get_notification_title_for_email(cls, notification, context):
        return _("%(table_name)s two-way sync update failed.") % {
            "table_name": notification.data["table_name"]
        }

    @classmethod
    def get_notification_description_for_email(cls, notification, context):
        return notification.data.get("error", "")


class TwoWaySyncDeactivatedNotificationType(
    EmailNotificationTypeMixin, NotificationType
):
    type = "two_way_sync_deactivated"
    has_web_frontend_route = True

    @classmethod
    def notify_admins(cls, data_sync):
        return notify_admins_in_workspace(
            data_sync.table.database.workspace,
            cls.type,
            _data_sync_data(data_sync),
        )

    @classmethod
    def get_notification_title_for_email(cls, notification, context):
        return _("%(table_name)s two-way sync deactivated.") % {
            "table_name": notification.data["table_name"]
        }

    @classmethod
    def get_notification_description_for_email(cls, notification, context):
        return _(
            "The two-way sync was deactivated because an update failed too many "
            "times consecutively. Please manually sync, and reactivate when the "
            "problem is resolved."
        )
