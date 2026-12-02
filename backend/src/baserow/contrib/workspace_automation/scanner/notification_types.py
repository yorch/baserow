from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.utils.translation import ngettext

from baserow.core.notifications.handler import NotificationHandler
from baserow.core.notifications.registries import (
    EmailNotificationTypeMixin,
    NotificationType,
)
from baserow.core.utils import get_embedded_share_url

User = get_user_model()


class DataScanNewResultsNotificationType(EmailNotificationTypeMixin, NotificationType):
    type = "data_scan_new_results"
    has_web_frontend_route = True

    @classmethod
    def notify_staff(cls, scan, new_results_count: int):
        """
        Tells every active staff user that a run of the scan found new matches.
        """

        recipients = User.objects.filter(is_staff=True, is_active=True)
        return NotificationHandler.create_direct_notification_for_users(
            cls.type,
            recipients,
            sender=None,
            data={
                "scan_id": scan.id,
                "scan_name": scan.name,
                "new_results_count": new_results_count,
            },
        )

    def get_web_frontend_url(self, notification):
        query = urlencode(
            {
                "scan_id": notification.data["scan_id"],
                "scan_name": notification.data["scan_name"],
            }
        )
        return get_embedded_share_url(f"admin/data-scanner/results?{query}")

    @classmethod
    def get_notification_title_for_email(cls, notification, context):
        count = notification.data["new_results_count"]
        return ngettext(
            "%(count)d new result found for %(scan_name)s",
            "%(count)d new results found for %(scan_name)s",
            count,
        ) % {"count": count, "scan_name": notification.data["scan_name"]}

    @classmethod
    def get_notification_description_for_email(cls, notification, context):
        count = notification.data["new_results_count"]
        return ngettext(
            'The data scanner "%(scan_name)s" found %(count)d new match during its '
            "latest run. Review the results in the admin panel.",
            'The data scanner "%(scan_name)s" found %(count)d new matches during its '
            "latest run. Review the results in the admin panel.",
            count,
        ) % {"count": count, "scan_name": notification.data["scan_name"]}
