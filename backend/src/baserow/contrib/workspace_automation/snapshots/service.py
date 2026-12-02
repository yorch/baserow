from typing import Any, Dict, List, Optional

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from baserow.core.exceptions import ApplicationDoesNotExist
from baserow.core.handler import CoreHandler
from baserow.core.models import Application, Workspace
from baserow.core.service import CoreService

from ..models import AutomaticSnapshotSchedule
from .constants import BULK_ACTION_APPLY, BULK_ACTION_RESET
from .handler import (
    AutomaticSnapshotScheduleHandler,
    get_min_interval_minutes,
    get_schedule_or_raise,
)
from .operations import (
    ReadApplicationAutomaticSnapshotScheduleOperationType,
    ReadWorkspaceAutomaticSnapshotScheduleOperationType,
    UpdateApplicationAutomaticSnapshotScheduleOperationType,
    UpdateWorkspaceAutomaticSnapshotScheduleOperationType,
)


class AutomaticSnapshotScheduleService:
    """
    Checks the permissions of the user before the schedules are read or changed.
    """

    def __init__(self):
        self.handler = AutomaticSnapshotScheduleHandler()

    # Helpers

    def get_application(
        self, user: AbstractUser, application_id: int, operation_type: str
    ) -> Application:
        application = CoreHandler().get_application(application_id)
        CoreHandler().check_permissions(
            user,
            operation_type,
            workspace=application.workspace,
            context=application,
        )
        return application

    def get_workspace(
        self, user: AbstractUser, workspace_id: int, operation_type: str
    ) -> Workspace:
        workspace = CoreHandler().get_workspace(workspace_id)
        CoreHandler().check_permissions(
            user, operation_type, workspace=workspace, context=workspace
        )
        return workspace

    # Application

    def get_application_overview(
        self, user: AbstractUser, application_id: int
    ) -> Dict[str, Any]:
        application = self.get_application(
            user,
            application_id,
            ReadApplicationAutomaticSnapshotScheduleOperationType.type,
        )
        own = self.handler.get_application_schedule(application)
        return {
            "last_run": self.handler.get_last_run(application),
            "state": self.handler.get_state(own),
            "schedule": own,
            "workspace_default": self.handler.get_workspace_default(
                application.workspace
            ),
            "min_interval_minutes": get_min_interval_minutes(),
        }

    def get_application_for_update(
        self, user: AbstractUser, application_id: int
    ) -> Application:
        return self.get_application(
            user,
            application_id,
            UpdateApplicationAutomaticSnapshotScheduleOperationType.type,
        )

    def create_application_schedule(
        self, user: AbstractUser, application: Application, values: Dict[str, Any]
    ) -> AutomaticSnapshotSchedule:
        CoreHandler().check_permissions(
            user,
            UpdateApplicationAutomaticSnapshotScheduleOperationType.type,
            workspace=application.workspace,
            context=application,
        )
        return self.handler.create_schedule(
            application.workspace, application, **values
        )

    def get_application_schedule_for_update(
        self, user: AbstractUser, application: Application
    ) -> AutomaticSnapshotSchedule:
        CoreHandler().check_permissions(
            user,
            UpdateApplicationAutomaticSnapshotScheduleOperationType.type,
            workspace=application.workspace,
            context=application,
        )
        return get_schedule_or_raise(application.workspace, application)

    # Workspace

    def get_workspace_schedules(
        self, user: AbstractUser, workspace_id: int
    ) -> Dict[str, Any]:
        workspace = self.get_workspace(
            user,
            workspace_id,
            ReadWorkspaceAutomaticSnapshotScheduleOperationType.type,
        )
        visible_ids = [
            application.id
            for application in CoreService().list_applications_in_workspace(
                user, workspace, specific=False
            )
        ]
        return {
            "workspace_default": self.handler.get_workspace_default(workspace),
            "application_schedules": list(
                self.handler.get_application_schedules(workspace, visible_ids)
            ),
            "min_interval_minutes": get_min_interval_minutes(),
        }

    def get_workspace_for_update(
        self, user: AbstractUser, workspace_id: int
    ) -> Workspace:
        return self.get_workspace(
            user,
            workspace_id,
            UpdateWorkspaceAutomaticSnapshotScheduleOperationType.type,
        )

    def create_workspace_schedule(
        self, user: AbstractUser, workspace: Workspace, values: Dict[str, Any]
    ) -> AutomaticSnapshotSchedule:
        CoreHandler().check_permissions(
            user,
            UpdateWorkspaceAutomaticSnapshotScheduleOperationType.type,
            workspace=workspace,
            context=workspace,
        )
        return self.handler.create_schedule(workspace, None, **values)

    def get_workspace_schedule_for_update(
        self, user: AbstractUser, workspace: Workspace
    ) -> AutomaticSnapshotSchedule:
        CoreHandler().check_permissions(
            user,
            UpdateWorkspaceAutomaticSnapshotScheduleOperationType.type,
            workspace=workspace,
            context=workspace,
        )
        return get_schedule_or_raise(workspace, None)

    # Bulk

    def bulk(
        self,
        user: AbstractUser,
        workspace_id: int,
        application_ids: List[int],
        action: str,
        schedule_values: Optional[Dict[str, Any]] = None,
    ) -> None:
        """
        Applies one schedule to, or resets the schedule of, many applications at
        once. All the applications are checked first and the whole call is atomic.

        :raises ApplicationDoesNotExist: When an application isn't in the workspace
            or isn't visible for the user.
        """

        workspace = self.get_workspace(
            user,
            workspace_id,
            UpdateWorkspaceAutomaticSnapshotScheduleOperationType.type,
        )
        visible = {
            application.id: application
            for application in CoreService().list_applications_in_workspace(
                user, workspace, specific=False
            )
        }
        applications = []
        for application_id in dict.fromkeys(application_ids):
            application = visible.get(application_id)
            if application is None:
                raise ApplicationDoesNotExist()
            applications.append(application)

        for application in applications:
            CoreHandler().check_permissions(
                user,
                UpdateApplicationAutomaticSnapshotScheduleOperationType.type,
                workspace=workspace,
                context=application,
            )

        with transaction.atomic():
            if action == BULK_ACTION_APPLY:
                self.handler.apply_bulk(workspace, applications, schedule_values or {})
            elif action == BULK_ACTION_RESET:
                self.handler.reset_bulk(workspace, applications)
