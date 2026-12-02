from typing import Any, Dict

from baserow.core.models import Application, Workspace
from baserow.core.notifications.helpers import notify_admins_in_workspace
from baserow.core.notifications.registries import NotificationType


class AutomaticSnapshotFailedNotificationType(NotificationType):
    type = "automatic_snapshot_failed"

    @classmethod
    def notify_admins(
        cls,
        workspace: Workspace,
        schedule_id: int,
        application: Application,
        error: str,
    ):
        """
        Tells the admins of the workspace that the automatic snapshot of the
        application failed.
        """

        data: Dict[str, Any] = {
            "workspace_id": workspace.id,
            "schedule_id": schedule_id,
            "application_id": application.id,
            "application_name": application.name,
            "error": error,
        }
        return notify_admins_in_workspace(workspace, cls.type, data)
