"""
Turns the workspace role of an actor into the levels a field restriction compares
with. Baserow without a role based permission manager knows two roles: admins and
members. A member can edit the content and the structure of the workspace, so it counts
as an editor and a builder. A manager providing finer roles replaces
`get_role_levels_for_uid`.
"""

from typing import Dict, Iterable, Set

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


def get_role_levels(
    actors: Iterable, workspace: Workspace, include_trash: bool = False
) -> Dict[int, Set[str]]:
    """
    :param actors: The authenticated actors, of the same subject type.
    :param workspace: The workspace the roles are looked up in.
    :return: The levels of every actor, by actor id. Memoised for the request.
    """

    actors = list(actors)
    if not actors:
        return {}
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
