import json
from datetime import datetime
from typing import Any, Dict, Optional

from django.contrib.auth.models import AbstractUser
from django.db.models import QuerySet

from rest_framework.exceptions import PermissionDenied as DRFPermissionDenied

from baserow.api.sessions import get_user_remote_addr_ip
from baserow.core.action.registries import ActionType
from baserow.core.action.signals import ActionCommandType
from baserow.core.encoders import JSONEncoderSupportingDataClasses
from baserow.core.exceptions import WorkspaceDoesNotExist
from baserow.core.handler import CoreHandler
from baserow.core.models import Workspace
from baserow.core.registries import subject_type_registry
from baserow.core.user.identity import get_user_type

from ..models import AuditLogEntry
from .operations import ListWorkspaceAuditLogEntriesOperationType
from .rendering import message_id


def check_permissions_or_raise(
    user: AbstractUser, workspace_id: Optional[int] = None
) -> Optional[Workspace]:
    """
    Staff can read everything. Other users can read the log of the workspaces they
    administer.

    :param workspace_id: The workspace the log is read for, None for the whole
        instance.
    :raises WorkspaceDoesNotExist: When the workspace doesn't exist.
    :raises PermissionException: When a user may not read the workspace's log.
    :raises rest_framework.exceptions.PermissionDenied: For an instance wide
        request of someone who isn't staff.
    :return: The workspace, if any.
    """

    if workspace_id is None:
        if not user.is_staff:
            raise DRFPermissionDenied()
        return None

    workspace = CoreHandler().get_workspace(workspace_id)
    if not user.is_staff:
        CoreHandler().check_permissions(
            user,
            ListWorkspaceAuditLogEntriesOperationType.type,
            workspace=workspace,
            context=workspace,
        )
    return workspace


class AuditLogHandler:
    @classmethod
    def create_entry(
        cls,
        user,
        action_type: type[ActionType],
        action_params: Dict[str, Any],
        action_timestamp: datetime,
        action_command_type: ActionCommandType,
        workspace: Optional[Workspace] = None,
        action_uuid: Optional[str] = None,
    ) -> AuditLogEntry:
        """
        Stores the action with a snapshot of the actor and of the descriptions, so the
        entry still reads well when the user, workspace or action type is gone.
        """

        actor_fields = {}
        if user is not None and getattr(user, "id", None) is not None:
            subject_type = subject_type_registry.get_by_model(user)
            actor_fields = {
                "actor_id": user.id,
                "actor_type": subject_type.type,
                "actor_user_type": get_user_type(user),
                "actor_name": (subject_type.get_label(user) or "")[:254],
            }

        description = action_type.description
        params = json.loads(
            json.dumps(action_params, cls=JSONEncoderSupportingDataClasses)
        )
        return AuditLogEntry.objects.create(
            **actor_fields,
            workspace_id=workspace.id if workspace else None,
            workspace_name=workspace.name[:165] if workspace else None,
            action_uuid=action_uuid,
            action_type=action_type.type,
            action_timestamp=action_timestamp,
            action_params=params,
            action_command_type=action_command_type.value,
            original_action_short_descr=message_id(description.short),
            original_action_long_descr=message_id(description.long),
            original_action_context_descr=message_id(description.context),
            ip_address=get_user_remote_addr_ip(user) if user is not None else None,
        )

    @classmethod
    def get_entries(
        cls,
        workspace_id: Optional[int] = None,
        action_type: Optional[str] = None,
        from_timestamp: Optional[datetime] = None,
        to_timestamp: Optional[datetime] = None,
        actor_type: Optional[str] = None,
        actor_id: Optional[int] = None,
    ) -> QuerySet[AuditLogEntry]:
        """The entries that match every given filter, the newest first."""

        queryset = AuditLogEntry.objects.all()
        if workspace_id is not None:
            queryset = queryset.filter(workspace_id=workspace_id)
        if action_type:
            queryset = queryset.filter(action_type=action_type)
        if from_timestamp is not None:
            queryset = queryset.filter(action_timestamp__gte=from_timestamp)
        if to_timestamp is not None:
            queryset = queryset.filter(action_timestamp__lte=to_timestamp)
        if actor_type:
            queryset = queryset.filter(actor_type=actor_type)
        if actor_id is not None:
            queryset = queryset.filter(actor_id=actor_id)
        return queryset.order_by("-action_timestamp", "-id")


__all__ = ["AuditLogHandler", "check_permissions_or_raise", "WorkspaceDoesNotExist"]
