from typing import Dict, Optional

from django.db.models import Q

from baserow.core.exceptions import PermissionDenied
from baserow.core.registries import (
    PermissionManagerType,
    WorkspaceFilterDecision,
    operation_type_registry,
)

from .constants import MEMBER_ROLE_ALIAS, OPERATION_ALIASES
from .resolution import (
    WORKSPACE_SCOPE,
    compute_operation_decision,
    get_role_with_fallback,
    get_scope_key,
    load_workspace_roles,
    load_workspace_roles_for_actors,
)
from .roles import role_cache


class RolePermissionManagerType(PermissionManagerType):
    """
    Answers the permission checks with the roles of the actor: their role on the
    workspace, the roles they and their teams have on applications, tables and views,
    and the closest one to the object wins. See `RoleAssignmentHandler` for the rules.

    For a workspace the manager answers every check, so the sets of operations of the
    roles are the whole truth for the actors it supports.
    """

    type = "role"
    supported_actor_types = ["auth.User"]

    def check_multiple_permissions(self, checks, workspace=None, include_trash=False):
        if workspace is None:
            return {}

        actors = {check.actor for check in checks}
        loaded = load_workspace_roles_for_actors(
            [actor.id for actor in actors], [workspace.id]
        )
        roles_per_actor = {actor: loaded[actor.id][workspace.id] for actor in actors}

        chains = {}
        result: Dict = {}
        for check in checks:
            workspace_roles = roles_per_actor[check.actor]
            context = check.context if check.context is not None else workspace
            chain_key = (type(context), getattr(context, "id", None))
            if chain_key not in chains:
                chains[chain_key] = self._get_chain(context, workspace)
            chain = chains[chain_key]
            if chain and chain[0][0] == "database_field":
                role_sets = workspace_roles.get_roles_for_field_chain(chain)
            else:
                role_sets = [workspace_roles.get_roles_for_chain(chain)]

            operation_name = OPERATION_ALIASES.get(
                check.operation_name, check.operation_name
            )
            if any(
                operation_name in role.operations
                for roles in role_sets
                for role in roles
            ):
                result[check] = True
            else:
                result[check] = PermissionDenied(check.actor)
        return result

    @staticmethod
    def _get_chain(context, workspace):
        """
        :return: The keys of the context and its ancestors, the closest first. An
            object that isn't a known scope type is skipped and the nearest known
            parent decides instead. When no known scope is found at all the chain is
            empty, which no role gives access to: unknown objects are denied.
        """

        chain = []
        obj = context
        while obj is not None:
            try:
                chain.append(get_scope_key(obj))
            except Exception:  # noqa: BLE001
                pass
            get_parent = getattr(obj, "get_parent", None)
            try:
                obj = get_parent() if callable(get_parent) else None
            except Exception:  # noqa: BLE001
                obj = None
        return chain

    def get_permissions_object(self, actor, workspace=None):
        if workspace is None:
            return None

        workspace_roles = load_workspace_roles(actor, [workspace.id])[workspace.id]
        memo: dict = {}
        permissions = {}
        for operation_type in operation_type_registry.get_all():
            default, exceptions = compute_operation_decision(
                workspace_roles, operation_type.type, memo=memo
            )
            permissions[operation_type.type] = {
                "default": default,
                "exceptions": sorted(exceptions),
            }
        return permissions

    def filter_queryset(self, actor, operation_name, queryset, workspace=None):
        if workspace is None:
            return queryset

        workspace_roles = load_workspace_roles(actor, [workspace.id])[workspace.id]
        default, exceptions = compute_operation_decision(
            workspace_roles, operation_name, use_object_scope=True
        )
        if default:
            return queryset.exclude(id__in=exceptions) if exceptions else queryset
        return queryset.filter(id__in=exceptions) if exceptions else queryset.none()

    def filter_queryset_for_workspaces(
        self, actor, operation_name, queryset, workspaces
    ) -> Optional[Dict[int, WorkspaceFilterDecision]]:
        if not workspaces:
            return None

        roles_per_workspace = load_workspace_roles(
            actor, [workspace.id for workspace in workspaces]
        )
        decisions = {}
        memo: dict = {}
        for workspace in workspaces:
            default, exceptions = compute_operation_decision(
                roles_per_workspace[workspace.id],
                operation_name,
                use_object_scope=True,
                memo=memo,
            )
            if default:
                if exceptions:
                    decisions[workspace.id] = WorkspaceFilterDecision(
                        q=~Q(id__in=exceptions)
                    )
            elif exceptions:
                decisions[workspace.id] = WorkspaceFilterDecision(
                    q=Q(id__in=exceptions)
                )
            else:
                decisions[workspace.id] = WorkspaceFilterDecision(deny=True)
        return decisions or None

    def get_workspace_role_uid(self, role_uid, workspace):
        return get_role_with_fallback(role_uid).uid

    def is_workspace_role_uid_valid(self, role_uid, workspace):
        uid = "BUILDER" if role_uid == MEMBER_ROLE_ALIAS else role_uid
        role = role_cache.by_uid(uid)
        if role is None or role.hidden:
            return False
        return role.workspace_id is None or role.workspace_id == workspace.id

    def is_workspace_role_upgrade(self, current_role_uid, new_role_uid, workspace):
        new_uid = "BUILDER" if new_role_uid == MEMBER_ROLE_ALIAS else new_role_uid
        new_role = role_cache.by_uid(new_uid)
        if new_role is None:
            return False
        current_role = get_role_with_fallback(current_role_uid)
        return new_role.operations > current_role.operations


__all__ = ["RolePermissionManagerType", "WORKSPACE_SCOPE"]
