"""
Turns the workspace role of an actor into the levels a field restriction compares
with. Baserow without a role based permission manager knows two roles: admins and
members. A member can edit the content and the structure of the workspace, so it counts
as an editor and a builder. A manager providing finer roles replaces
`get_role_levels_for_uid`.
"""

from typing import Dict, Iterable, Set

from django.apps import apps

from baserow.core.cache import local_cache
from baserow.core.models import Workspace
from baserow.core.registries import subject_type_registry

from .constants import ROLE_ADMIN, ROLE_BUILDER, ROLE_EDITOR

LEVELS_BY_ROLE_UID = {
    "ADMIN": {ROLE_ADMIN, ROLE_BUILDER, ROLE_EDITOR},
    "MEMBER": {ROLE_BUILDER, ROLE_EDITOR},
    # The workspace roles stored by the role based permission manager (rbac). Lower
    # roles (commenter, viewer, no access) can't edit content, so they get no level.
    "BUILDER": {ROLE_BUILDER, ROLE_EDITOR},
    "EDITOR": {ROLE_EDITOR},
}


def get_role_levels_for_uid(role_uid: str | None) -> Set[str]:
    """
    :param role_uid: The role of the actor in the workspace.
    :return: The levels the role has, empty for no access.
    """

    return LEVELS_BY_ROLE_UID.get(role_uid, set())


def _get_role_levels(role) -> Set[str]:
    """
    :param role: A role of the role based permission manager (rbac).
    :return: The levels it gives. A role this module doesn't know, such as a custom
        one, is an editor when it may update rows.
    """

    if role.uid in LEVELS_BY_ROLE_UID:
        return get_role_levels_for_uid(role.uid)
    if "database.table.update_row" in role.operations:
        return {ROLE_EDITOR}
    return set()


def _get_rbac_role_levels(
    actors: list, workspace: Workspace, context
) -> Dict[int, Set[str]]:
    """
    Resolves the levels from the roles the actors effectively have on the context,
    the table of a field: the closest role on the table, its database or the
    workspace wins, and the roles of their teams count as well. The roles are loaded
    for all the actors at once and kept for the request.
    """

    from baserow.contrib.rbac.resolution import (
        get_context_chain,
        get_scope_key,
        load_workspace_roles_for_actors,
    )

    table = getattr(context, "table", None) or context
    is_field = getattr(context, "table", None) is not None
    try:
        chain = get_context_chain(table)
    except Exception:  # noqa: BLE001
        # Something outside of the scope hierarchy is judged by the workspace roles.
        chain = [get_scope_key(workspace)]
    loaded = load_workspace_roles_for_actors([a.id for a in actors], [workspace.id])
    result = {}
    for actor in actors:
        levels: Set[str] = set()
        workspace_roles = loaded[actor.id][workspace.id]
        role_sets = (
            workspace_roles.get_roles_for_field_chain(chain)
            if is_field
            else [workspace_roles.get_roles_for_chain(chain)]
        )
        for roles in role_sets:
            for role in roles:
                levels |= _get_role_levels(role)
        result[actor.id] = levels
    return result


def get_role_levels(
    actors: Iterable,
    workspace: Workspace,
    include_trash: bool = False,
    context=None,
) -> Dict[int, Set[str]]:
    """
    :param actors: The authenticated actors, of the same subject type.
    :param workspace: The workspace the roles are looked up in.
    :param context: The field, or table, the levels are for. With the role based
        permission manager installed the roles that apply to its table are used, so
        a role given on a database or table, or through a team, counts. Without
        one the workspace role is used.
    :return: The levels of every actor, by actor id. Memoised for the request.
    """

    actors = list(actors)
    if not actors:
        return {}
    if context is not None and apps.is_installed("baserow.contrib.rbac"):
        return _get_rbac_role_levels(actors, workspace, context)
    subject_type = subject_type_registry.get_by_model(actors[0])
    cache_key = f"field_permissions_roles_{subject_type.type}_{workspace.id}"
    cached = local_cache.get(cache_key, dict)
    missing = [actor for actor in actors if actor.id not in cached]
    if missing:
        role_uids = subject_type.get_workspace_role_uids(
            missing, workspace, include_trash=include_trash
        )
        for actor in missing:
            cached[actor.id] = get_role_levels_for_uid(role_uids.get(actor.id))
    return {actor.id: cached[actor.id] for actor in actors}
