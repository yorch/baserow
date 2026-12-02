"""
Connects the participation rules to the role based access control app, when it is
installed. The rules only ever narrow what roles allow: whoever a rule lets in must
also be allowed to take part by their role, and "admin" means an admin by role.
"""

from typing import Iterable, Optional

from django.apps import apps

from baserow.core.models import Workspace, WorkspaceUser
from baserow.core.registries import permission_manager_type_registry
from baserow.core.types import PermissionCheck

# Taking part in a conversation needs the same role operation whatever the rule is.
PARTICIPATION_OPERATION = "agent_application.create_message"


def rbac_installed() -> bool:
    return apps.is_installed("baserow.contrib.rbac")


def get_admin_flags(
    user_ids: Iterable[int], workspace_ids: Iterable[int]
) -> dict[tuple[int, int], bool]:
    """
    :param user_ids: The users to look up.
    :param workspace_ids: The workspaces they are looked up in.
    :return: Whether each (workspace id, user id) pair is an admin. Users without a
        role or a membership in the workspace are missing. With the rbac app the
        answer comes from the roles, teams included; without it from the membership.
    """

    user_ids = list(dict.fromkeys(user_ids))
    workspace_ids = list(dict.fromkeys(workspace_ids))
    members = set(
        WorkspaceUser.objects.filter(
            user_id__in=user_ids, workspace_id__in=workspace_ids
        ).values_list("workspace_id", "user_id")
    )
    if not rbac_installed():
        admins = set(
            WorkspaceUser.objects.filter(
                user_id__in=user_ids,
                workspace_id__in=workspace_ids,
                permissions="ADMIN",
            ).values_list("workspace_id", "user_id")
        )
        return {pair: pair in admins for pair in members}

    from baserow.contrib.rbac.constants import ADMIN_ROLE_UID
    from baserow.contrib.rbac.resolution import load_workspace_roles_for_actors

    loaded = load_workspace_roles_for_actors(user_ids, workspace_ids)
    return {
        (workspace_id, user_id): any(
            role.uid == ADMIN_ROLE_UID
            for role in loaded[user_id][workspace_id].workspace_entry.roles
        )
        for workspace_id, user_id in members
    }


def get_participation_decisions(
    checks: list[PermissionCheck], workspace: Optional[Workspace] = None
) -> dict[PermissionCheck, bool]:
    """
    Asks the role manager whether the actors of the checks may take part in the
    conversations of the agents the checks name.

    :param checks: Checks whose context is an agent.
    :param workspace: The workspace of the checks, taken from the agents if missing.
    :return: Whether the roles allow each check. Without the rbac app, or when it
        has no manager registered, everything is allowed: the later managers apply
        the workspace membership as usual.
    """

    if not checks:
        return {}
    if not rbac_installed() or "role" not in permission_manager_type_registry.registry:
        return {check: True for check in checks}

    manager = permission_manager_type_registry.get("role")
    by_workspace: dict[int, list[PermissionCheck]] = {}
    for check in checks:
        by_workspace.setdefault(check.context.workspace_id, []).append(check)

    decisions: dict[PermissionCheck, bool] = {}
    for workspace_id, group in by_workspace.items():
        target = workspace if workspace and workspace.id == workspace_id else None
        target = target or group[0].context.workspace
        translated = {
            check: PermissionCheck(check.actor, PARTICIPATION_OPERATION, check.context)
            for check in group
        }
        answers = manager.check_multiple_permissions(
            list(translated.values()), target
        )
        for original, asked in translated.items():
            decisions[original] = answers.get(asked) is True
    return decisions
