import dataclasses
from typing import Any, Dict, Optional

from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext_lazy as _

from baserow.core.action.models import Action
from baserow.core.action.registries import (
    ActionScopeStr,
    ActionTypeDescription,
    UndoableActionType,
)
from baserow.core.action.scopes import WorkspaceActionScopeType
from baserow.core.handler import CoreHandler
from baserow.core.models import Application, Workspace

from ..models import AutomaticSnapshotSchedule
from .handler import SCHEDULE_FIELDS, AutomaticSnapshotScheduleHandler
from .operations import (
    UpdateApplicationAutomaticSnapshotScheduleOperationType,
    UpdateWorkspaceAutomaticSnapshotScheduleOperationType,
)
from .service import AutomaticSnapshotScheduleService

WORKSPACE_CONTEXT = _('in workspace "%(workspace_name)s" (%(workspace_id)s).')


def schedule_values(schedule: AutomaticSnapshotSchedule) -> Dict[str, Any]:
    """
    :return: The editable values of the schedule, which are enough to recreate it.
    """

    return {field: getattr(schedule, field) for field in SCHEDULE_FIELDS}


@dataclasses.dataclass
class ScheduleActionParams:
    workspace_id: int
    workspace_name: str
    application_id: Optional[int]
    application_name: Optional[str]
    schedule_id: int
    original_values: Optional[Dict[str, Any]] = None
    new_values: Optional[Dict[str, Any]] = None


class _ScheduleActionType(UndoableActionType):
    """
    Base of the actions that change an automatic snapshot schedule of an application
    or the default one of a workspace. Undoing and redoing find the schedule through
    its target, because a recreated schedule gets a new id.
    """

    Params = ScheduleActionParams

    @classmethod
    def scope(cls, workspace_id: int) -> ActionScopeStr:
        return WorkspaceActionScopeType.value(workspace_id)

    @classmethod
    def _register(
        cls,
        user: AbstractUser,
        workspace: Workspace,
        application: Optional[Application],
        schedule_id: int,
        original_values: Optional[Dict[str, Any]] = None,
        new_values: Optional[Dict[str, Any]] = None,
    ):
        cls.register_action(
            user,
            cls.Params(
                workspace_id=workspace.id,
                workspace_name=workspace.name,
                application_id=application.id if application else None,
                application_name=application.name if application else None,
                schedule_id=schedule_id,
                original_values=original_values,
                new_values=new_values,
            ),
            cls.scope(workspace.id),
            workspace=workspace,
        )

    # Helpers for undo and redo

    @classmethod
    def _target(cls, user: AbstractUser, params: ScheduleActionParams):
        core_handler = CoreHandler()
        workspace = core_handler.get_workspace(params.workspace_id)
        application = (
            core_handler.get_application(params.application_id)
            if params.application_id
            else None
        )
        if application is not None:
            core_handler.check_permissions(
                user,
                UpdateApplicationAutomaticSnapshotScheduleOperationType.type,
                workspace=workspace,
                context=application,
            )
        else:
            core_handler.check_permissions(
                user,
                UpdateWorkspaceAutomaticSnapshotScheduleOperationType.type,
                workspace=workspace,
                context=workspace,
            )
        return workspace, application

    @classmethod
    def _find(cls, workspace, application) -> Optional[AutomaticSnapshotSchedule]:
        handler = AutomaticSnapshotScheduleHandler()
        if application is not None:
            return handler.get_application_schedule(application)
        return handler.get_workspace_default(workspace)

    @classmethod
    def _delete(cls, user: AbstractUser, params: ScheduleActionParams):
        workspace, application = cls._target(user, params)
        schedule = cls._find(workspace, application)
        if schedule is not None:
            AutomaticSnapshotScheduleHandler().delete_schedule(schedule)

    @classmethod
    def _restore(
        cls, user: AbstractUser, params: ScheduleActionParams, values: Dict[str, Any]
    ):
        workspace, application = cls._target(user, params)
        if cls._find(workspace, application) is None:
            AutomaticSnapshotScheduleHandler().restore_schedule(
                workspace, application, values
            )

    @classmethod
    def _set_values(
        cls, user: AbstractUser, params: ScheduleActionParams, values: Dict[str, Any]
    ):
        workspace, application = cls._target(user, params)
        schedule = cls._find(workspace, application)
        handler = AutomaticSnapshotScheduleHandler()
        if schedule is None:
            handler.restore_schedule(workspace, application, values)
        else:
            handler.update_schedule(schedule, **values)


class _CreateScheduleActionType(_ScheduleActionType):
    @classmethod
    def undo(cls, user, params: ScheduleActionParams, action_being_undone: Action):
        cls._delete(user, params)

    @classmethod
    def redo(cls, user, params: ScheduleActionParams, action_being_redone: Action):
        cls._restore(user, params, params.new_values)


class _UpdateScheduleActionType(_ScheduleActionType):
    @classmethod
    def undo(cls, user, params: ScheduleActionParams, action_being_undone: Action):
        cls._set_values(user, params, params.original_values)

    @classmethod
    def redo(cls, user, params: ScheduleActionParams, action_being_redone: Action):
        cls._set_values(user, params, params.new_values)


class _DeleteScheduleActionType(_ScheduleActionType):
    @classmethod
    def undo(cls, user, params: ScheduleActionParams, action_being_undone: Action):
        cls._restore(user, params, params.original_values)

    @classmethod
    def redo(cls, user, params: ScheduleActionParams, action_being_redone: Action):
        cls._delete(user, params)


class CreateWorkspaceAutomaticSnapshotScheduleActionType(_CreateScheduleActionType):
    type = "create_workspace_automatic_snapshot_schedule"
    description = ActionTypeDescription(
        _("Create workspace automatic snapshot schedule"),
        _(
            "Automatic snapshot schedule (%(schedule_id)s) created for workspace "
            '"%(workspace_name)s" (%(workspace_id)s).'
        ),
        WORKSPACE_CONTEXT,
    )

    @classmethod
    def do(
        cls, user: AbstractUser, workspace: Workspace, values: Dict[str, Any]
    ) -> AutomaticSnapshotSchedule:
        schedule = AutomaticSnapshotScheduleService().create_workspace_schedule(
            user, workspace, values
        )
        cls._register(
            user, workspace, None, schedule.id, new_values=schedule_values(schedule)
        )
        return schedule


class UpdateWorkspaceAutomaticSnapshotScheduleActionType(_UpdateScheduleActionType):
    type = "update_workspace_automatic_snapshot_schedule"
    description = ActionTypeDescription(
        _("Update workspace automatic snapshot schedule"),
        _(
            "Automatic snapshot schedule (%(schedule_id)s) updated for workspace "
            '"%(workspace_name)s" (%(workspace_id)s).'
        ),
        WORKSPACE_CONTEXT,
    )

    @classmethod
    def do(
        cls, user: AbstractUser, workspace: Workspace, values: Dict[str, Any]
    ) -> AutomaticSnapshotSchedule:
        service = AutomaticSnapshotScheduleService()
        schedule = service.get_workspace_schedule_for_update(user, workspace)
        original = schedule_values(schedule)
        schedule = service.handler.update_schedule(schedule, **values)
        cls._register(
            user,
            workspace,
            None,
            schedule.id,
            original_values=original,
            new_values=schedule_values(schedule),
        )
        return schedule


class DeleteWorkspaceAutomaticSnapshotScheduleActionType(_DeleteScheduleActionType):
    type = "delete_workspace_automatic_snapshot_schedule"
    description = ActionTypeDescription(
        _("Delete workspace automatic snapshot schedule"),
        _(
            "Automatic snapshot schedule (%(schedule_id)s) deleted for workspace "
            '"%(workspace_name)s" (%(workspace_id)s).'
        ),
        WORKSPACE_CONTEXT,
    )

    @classmethod
    def do(cls, user: AbstractUser, workspace: Workspace) -> None:
        service = AutomaticSnapshotScheduleService()
        schedule = service.get_workspace_schedule_for_update(user, workspace)
        original = schedule_values(schedule)
        schedule_id = schedule.id
        service.handler.delete_schedule(schedule)
        cls._register(user, workspace, None, schedule_id, original_values=original)


class CreateApplicationAutomaticSnapshotScheduleActionType(_CreateScheduleActionType):
    type = "create_application_automatic_snapshot_schedule"
    description = ActionTypeDescription(
        _("Create application automatic snapshot schedule"),
        _(
            "Automatic snapshot schedule (%(schedule_id)s) created for application "
            '"%(application_name)s" (%(application_id)s).'
        ),
        WORKSPACE_CONTEXT,
    )

    @classmethod
    def do(
        cls, user: AbstractUser, application: Application, values: Dict[str, Any]
    ) -> AutomaticSnapshotSchedule:
        schedule = AutomaticSnapshotScheduleService().create_application_schedule(
            user, application, values
        )
        cls._register(
            user,
            application.workspace,
            application,
            schedule.id,
            new_values=schedule_values(schedule),
        )
        return schedule


class UpdateApplicationAutomaticSnapshotScheduleActionType(_UpdateScheduleActionType):
    type = "update_application_automatic_snapshot_schedule"
    description = ActionTypeDescription(
        _("Update application automatic snapshot schedule"),
        _(
            "Automatic snapshot schedule (%(schedule_id)s) updated for application "
            '"%(application_name)s" (%(application_id)s).'
        ),
        WORKSPACE_CONTEXT,
    )

    @classmethod
    def do(
        cls, user: AbstractUser, application: Application, values: Dict[str, Any]
    ) -> AutomaticSnapshotSchedule:
        service = AutomaticSnapshotScheduleService()
        schedule = service.get_application_schedule_for_update(user, application)
        original = schedule_values(schedule)
        schedule = service.handler.update_schedule(schedule, **values)
        cls._register(
            user,
            application.workspace,
            application,
            schedule.id,
            original_values=original,
            new_values=schedule_values(schedule),
        )
        return schedule


class DeleteApplicationAutomaticSnapshotScheduleActionType(_DeleteScheduleActionType):
    type = "delete_application_automatic_snapshot_schedule"
    description = ActionTypeDescription(
        _("Delete application automatic snapshot schedule"),
        _(
            "Automatic snapshot schedule (%(schedule_id)s) deleted for application "
            '"%(application_name)s" (%(application_id)s).'
        ),
        WORKSPACE_CONTEXT,
    )

    @classmethod
    def do(cls, user: AbstractUser, application: Application) -> None:
        service = AutomaticSnapshotScheduleService()
        schedule = service.get_application_schedule_for_update(user, application)
        original = schedule_values(schedule)
        schedule_id = schedule.id
        service.handler.delete_schedule(schedule)
        cls._register(
            user,
            application.workspace,
            application,
            schedule_id,
            original_values=original,
        )
