"""
Works out which roles apply to an actor on every part of a workspace. The result is a
list of scope entries, from which both the answer to a permission check and the
permission object of the frontend follow. See `RoleAssignmentHandler` for the rules.
"""

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Dict, Iterable, List, Optional, Set, Tuple

from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from baserow.core.cache import local_cache
from baserow.core.models import Application, User, Workspace, WorkspaceUser
from baserow.core.registries import (
    object_scope_type_registry,
    operation_type_registry,
)

from .constants import (
    ADMIN_ROLE_UID,
    FIELD_PERMISSION_EDITOR_ROLE_UID,
    MEMBER_ROLE_ALIAS,
    get_no_access_role_uid,
    get_no_role_low_priority_role_uid,
    get_read_only_role_uid,
    get_role_assignable_object_map,
)
from .models import RoleAssignment, Team, TeamSubject
from .roles import CachedRole, role_cache

ScopeKey = Tuple[str, int]

WORKSPACE_SCOPE = "workspace"
CACHE_KEY_PREFIX = "rbac_roles_"


def clear_resolution_cache() -> None:
    """Forgets the roles computed during the current request."""

    local_cache.delete(f"{CACHE_KEY_PREFIX}*")


@lru_cache(maxsize=None)
def _assignable_scope_types() -> Tuple[str, ...]:
    """
    The names of the scope types that can get a role, ordered from the highest in the
    hierarchy to the lowest.
    """

    names = list(get_role_assignable_object_map().keys())
    return tuple(sorted(names, key=lambda n: object_scope_type_registry.get(n).level))


def reset_scope_type_caches() -> None:
    _assignable_scope_types.cache_clear()


def get_key_type(scope_type) -> str:
    """
    Role scopes are the base models: every kind of application is an `application` and
    every kind of view a `database_view`. Any other scope type keeps its own name.
    """

    model_class = scope_type.model_class
    for name in _assignable_scope_types():
        base_class = object_scope_type_registry.get(name).model_class
        if isinstance(model_class, type) and issubclass(model_class, base_class):
            return name
    return scope_type.type


def get_scope_key(obj) -> ScopeKey:
    return (get_key_type(object_scope_type_registry.get_by_model(obj)), obj.id)


def get_context_chain(context) -> List[ScopeKey]:
    """The key of the context and of all its ancestors, the closest first."""

    chain = []
    obj = context
    while obj is not None:
        chain.append(get_scope_key(obj))
        obj = obj.get_parent()
    return chain


def get_scope_model(key_type: str):
    return object_scope_type_registry.get(key_type).model_class


@dataclass
class ScopeEntry:
    key: ScopeKey
    # The keys of the scopes above, the closest first, ending with the workspace.
    ancestors: Tuple[ScopeKey, ...]
    roles: List[CachedRole]
    own_admin: bool = False
    # Whether the role is held by the actor itself, not through teams.
    own: bool = False
    # The teams of the actor that hold a role on the scope, with the role.
    team_roles: List[Tuple[int, CachedRole]] = field(default_factory=list)
    operations: frozenset = field(default_factory=frozenset)

    def __post_init__(self):
        operations: Set[str] = set()
        for role in self.roles:
            operations |= role.operations
        self.operations = frozenset(operations)

    @property
    def has_access(self) -> bool:
        no_access = get_no_access_role_uid()
        return any(role.uid != no_access for role in self.roles)


@dataclass
class WorkspaceRoles:
    """The scope entries of one actor in one workspace."""

    workspace_id: int
    entries: Dict[ScopeKey, ScopeEntry]

    @property
    def workspace_key(self) -> ScopeKey:
        return (WORKSPACE_SCOPE, self.workspace_id)

    @property
    def workspace_entry(self) -> ScopeEntry:
        return self.entries[self.workspace_key]

    @property
    def is_admin(self) -> bool:
        return self.workspace_entry.own_admin

    def sorted_scoped_entries(self) -> List[ScopeEntry]:
        order = {name: i for i, name in enumerate(_assignable_scope_types())}
        return sorted(
            (e for k, e in self.entries.items() if k != self.workspace_key),
            key=lambda e: (order.get(e.key[0], len(order)), e.key[1]),
        )

    def readable_ancestor_keys(self) -> Set[ScopeKey]:
        """The keys of the scopes above the ones the actor holds a role on."""

        keys: Set[ScopeKey] = set()
        for entry in self.entries.values():
            if entry.key != self.workspace_key and entry.has_access:
                keys.update(entry.ancestors)
        return keys

    def get_roles_for_chain(self, chain: List[ScopeKey]) -> List[CachedRole]:
        """
        The roles that apply to an object whose key and ancestors are given: the roles
        of the closest scope the actor has a role on, plus the read only role when the
        actor holds a role on something inside the object.
        """

        no_access = role_cache.by_uid(get_no_access_role_uid())
        if not chain or chain[-1] != self.workspace_key:
            return [no_access]

        roles = [no_access]
        for key in chain:
            entry = self.entries.get(key)
            if entry is not None:
                roles = entry.roles
                break

        if chain[0] in self.readable_ancestor_keys():
            read_only = role_cache.by_uid(get_read_only_role_uid())
            if read_only is not None:
                roles = [*roles, read_only]
        return roles

    def get_roles_for_field_chain(
        self, chain: List[ScopeKey]
    ) -> List[List[CachedRole]]:
        """
        The role sets that apply to a field of a table: the roles of the usual
        table chain and the roles this actor has on restricted views of that
        table. A restricted view role lets the actor write the fields of the
        view while editing its rows, without a table-level role.
        """

        role_sets = [self.get_roles_for_chain(chain)]
        table_key = next((key for key in chain if key[0] == "database_table"), None)
        if table_key is not None:
            for key, entry in self.entries.items():
                if (
                    key[0] == "database_view"
                    and entry.has_access
                    and table_key in entry.ancestors
                ):
                    role_sets.append(entry.roles)
        return role_sets


def _resolve_alias(uid: Optional[str]) -> str:
    if uid is None:
        return get_no_access_role_uid()
    return "BUILDER" if uid == MEMBER_ROLE_ALIAS else uid


def get_role_with_fallback(uid: Optional[str]) -> CachedRole:
    """
    :return: The role of the uid, `NO_ACCESS` for an unknown one.
    """

    return role_cache.by_uid(_resolve_alias(uid)) or role_cache.by_uid(
        get_no_access_role_uid()
    )


def _is_scoped_role(role: CachedRole) -> bool:
    """
    "No role" and the internal marker mean something at the workspace level only.
    """

    return role.uid not in (
        get_no_role_low_priority_role_uid(),
        FIELD_PERMISSION_EDITOR_ROLE_UID,
    )


def _content_type_key_type(content_type: ContentType) -> Optional[str]:
    model_class = content_type.model_class()
    if model_class is None:
        return None
    for name in _assignable_scope_types():
        base_class = object_scope_type_registry.get(name).model_class
        if issubclass(model_class, base_class):
            return name
    return None


def _load_scope_ancestors(
    scope_ids_per_type: Dict[str, Set[int]], workspace_ids: Iterable[int]
) -> Dict[ScopeKey, Tuple[ScopeKey, ...]]:
    """
    Finds the scopes that still exist, aren't trashed and belong to one of the
    workspaces, with the keys of their ancestors.
    """

    from baserow.contrib.database.table.models import Table
    from baserow.contrib.database.views.models import View

    result: Dict[ScopeKey, Tuple[ScopeKey, ...]] = {}
    workspace_ids = list(workspace_ids)

    application_ids = scope_ids_per_type.get("application")
    if application_ids:
        for app_id, workspace_id in Application.objects.filter(
            id__in=application_ids, workspace_id__in=workspace_ids
        ).values_list("id", "workspace_id"):
            result[("application", app_id)] = ((WORKSPACE_SCOPE, workspace_id),)

    table_ids = scope_ids_per_type.get("database_table")
    if table_ids:
        for table_id, database_id, workspace_id in Table.objects.filter(
            id__in=table_ids,
            database__workspace_id__in=workspace_ids,
            database__trashed=False,
        ).values_list("id", "database_id", "database__workspace_id"):
            result[("database_table", table_id)] = (
                ("application", database_id),
                (WORKSPACE_SCOPE, workspace_id),
            )

    view_ids = scope_ids_per_type.get("database_view")
    if view_ids:
        for view_id, table_id, database_id, workspace_id in View.objects.filter(
            id__in=view_ids,
            table__database__workspace_id__in=workspace_ids,
            table__database__trashed=False,
            table__trashed=False,
        ).values_list(
            "id", "table_id", "table__database_id", "table__database__workspace_id"
        ):
            result[("database_view", view_id)] = (
                ("database_table", table_id),
                ("application", database_id),
                (WORKSPACE_SCOPE, workspace_id),
            )

    return result


def load_workspace_roles(actor, workspace_ids: List[int]) -> Dict[int, WorkspaceRoles]:
    """
    Computes the scope entries of the actor in each of the workspaces, with a constant
    number of queries. The result is cached for the rest of the request, until
    `clear_resolution_cache` is called.
    """

    return load_workspace_roles_for_actors([actor.id], workspace_ids)[actor.id]


def load_workspace_roles_for_actors(
    actor_ids: Iterable[int], workspace_ids: List[int]
) -> Dict[int, Dict[int, WorkspaceRoles]]:
    """
    Same as `load_workspace_roles`, but for many actors at once. The number of queries
    doesn't depend on the number of actors.

    :return: The roles per actor id and then per workspace id.
    """

    actor_ids = list(dict.fromkeys(actor_ids))
    result: Dict[int, Dict[int, WorkspaceRoles]] = {a: {} for a in actor_ids}
    missing_actors: Set[int] = set()
    missing_workspaces: Set[int] = set()
    for actor_id in actor_ids:
        for workspace_id in workspace_ids:
            cached = local_cache.get_if_cached(
                f"{CACHE_KEY_PREFIX}{actor_id}_{workspace_id}"
            )
            if cached is not None:
                result[actor_id][workspace_id] = cached
            else:
                missing_actors.add(actor_id)
                missing_workspaces.add(workspace_id)

    if missing_actors:
        computed = _compute_workspace_roles(
            sorted(missing_actors), sorted(missing_workspaces)
        )
        for (actor_id, workspace_id), workspace_roles in computed.items():
            if workspace_id in result[actor_id]:
                continue
            local_cache.get(
                f"{CACHE_KEY_PREFIX}{actor_id}_{workspace_id}",
                lambda wr=workspace_roles: wr,
            )
            result[actor_id][workspace_id] = workspace_roles
    return result


def _compute_workspace_roles(
    actor_ids: List[int], workspace_ids: List[int]
) -> Dict[Tuple[int, int], WorkspaceRoles]:
    user_type = ContentType.objects.get_for_model(User)
    team_type = ContentType.objects.get_for_model(Team)

    stored_roles = {
        (user_id, workspace_id): permissions
        for user_id, workspace_id, permissions in (
            WorkspaceUser.objects_and_identities_and_trash.filter(
                user_id__in=actor_ids, workspace_id__in=workspace_ids
            ).values_list("user_id", "workspace_id", "permissions")
        )
    }

    team_ids_per_actor: Dict[Tuple[int, int], Set[int]] = {}
    for actor_id, team_id, workspace_id in TeamSubject.objects.filter(
        subject_type=user_type,
        subject_id__in=actor_ids,
        team__workspace_id__in=workspace_ids,
        team__trashed=False,
    ).values_list("subject_id", "team_id", "team__workspace_id"):
        team_ids_per_actor.setdefault((actor_id, workspace_id), set()).add(team_id)
    all_team_ids = {t for ids in team_ids_per_actor.values() for t in ids}

    subject_filter = Q(subject_type=user_type, subject_id__in=actor_ids)
    if all_team_ids:
        subject_filter |= Q(subject_type=team_type, subject_id__in=all_team_ids)
    assignments = list(
        RoleAssignment.objects.filter(
            subject_filter, workspace_id__in=workspace_ids
        ).select_related("scope_type")
    )

    # Collect the scopes of the assignments that can still be resolved.
    scope_ids_per_type: Dict[str, Set[int]] = {}
    key_types: Dict[int, Optional[str]] = {}
    for assignment in assignments:
        content_type_id = assignment.scope_type_id
        if content_type_id not in key_types:
            key_types[content_type_id] = _content_type_key_type(assignment.scope_type)
        key_type = key_types[content_type_id]
        if key_type is None or key_type == WORKSPACE_SCOPE:
            continue
        scope_ids_per_type.setdefault(key_type, set()).add(assignment.scope_id)
    scope_ancestors = _load_scope_ancestors(scope_ids_per_type, workspace_ids)

    assignments_per_workspace: Dict[int, List[RoleAssignment]] = {}
    for assignment in assignments:
        assignments_per_workspace.setdefault(assignment.workspace_id, []).append(
            assignment
        )

    no_access = role_cache.by_uid(get_no_access_role_uid())
    fallback_uid = get_no_role_low_priority_role_uid()
    result: Dict[Tuple[int, int], WorkspaceRoles] = {}

    for actor_id in actor_ids:
        for workspace_id in workspace_ids:
            result[(actor_id, workspace_id)] = _compute_actor_workspace_roles(
                actor_id,
                workspace_id,
                stored_roles.get((actor_id, workspace_id)),
                team_ids_per_actor.get((actor_id, workspace_id), set()),
                assignments_per_workspace.get(workspace_id, []),
                key_types,
                scope_ancestors,
                user_type.id,
                team_type.id,
                no_access,
                fallback_uid,
            )
    return result


def _compute_actor_workspace_roles(
    actor_id,
    workspace_id,
    stored_role,
    team_ids,
    workspace_assignments,
    key_types,
    scope_ancestors,
    user_type_id,
    team_type_id,
    no_access,
    fallback_uid,
) -> WorkspaceRoles:
    workspace_key = (WORKSPACE_SCOPE, workspace_id)
    own_role = get_role_with_fallback(stored_role)

    if own_role.uid == ADMIN_ROLE_UID:
        return WorkspaceRoles(
            workspace_id,
            {workspace_key: ScopeEntry(workspace_key, (), [own_role], True, True)},
        )

    own_by_scope: Dict[ScopeKey, CachedRole] = {}
    team_by_scope: Dict[ScopeKey, List[Tuple[int, CachedRole]]] = {}
    for assignment in workspace_assignments:
        is_team = assignment.subject_type_id == team_type_id
        if is_team:
            if assignment.subject_id not in team_ids:
                continue
        elif assignment.subject_type_id != user_type_id or (
            assignment.subject_id != actor_id
        ):
            continue
        key_type = key_types.get(assignment.scope_type_id)
        if key_type is None:
            continue
        key = (key_type, assignment.scope_id)
        role = role_cache.by_id(assignment.role_id)
        if role is None:
            continue
        if key_type == WORKSPACE_SCOPE:
            # The workspace role of a person lives on their membership.
            if is_team and key[1] == workspace_id and _is_scoped_role(role):
                team_by_scope.setdefault(key, []).append((assignment.subject_id, role))
            continue
        if key not in scope_ancestors or not _is_scoped_role(role):
            continue
        if is_team:
            team_by_scope.setdefault(key, []).append((assignment.subject_id, role))
        else:
            own_by_scope[key] = role

    entries: Dict[ScopeKey, ScopeEntry] = {}
    if own_role.uid != fallback_uid:
        entries[workspace_key] = ScopeEntry(workspace_key, (), [own_role], own=True)
    else:
        team_roles = team_by_scope.get(workspace_key, [])
        entries[workspace_key] = ScopeEntry(
            workspace_key,
            (),
            _unique([role for _, role in team_roles]) or [no_access],
            team_roles=team_roles,
        )

    for key in {*own_by_scope, *(k for k in team_by_scope if k != workspace_key)}:
        if key in own_by_scope:
            role = own_by_scope[key]
            entries[key] = ScopeEntry(
                key,
                scope_ancestors[key],
                [role],
                own_admin=role.uid == ADMIN_ROLE_UID,
                own=True,
                team_roles=team_by_scope.get(key, []),
            )
        else:
            entries[key] = ScopeEntry(
                key,
                scope_ancestors[key],
                _unique([role for _, role in team_by_scope[key]]),
                team_roles=team_by_scope[key],
            )

    # An own administrator role can't be restricted from below.
    admin_keys = [k for k, e in entries.items() if e.own_admin]
    if admin_keys:
        entries = {
            k: e
            for k, e in entries.items()
            if not any(admin_key in e.ancestors for admin_key in admin_keys)
        }
    return WorkspaceRoles(workspace_id, entries)


def _unique(roles: List[CachedRole]) -> List[CachedRole]:
    seen = set()
    unique = []
    for role in roles:
        if role.id not in seen:
            seen.add(role.id)
            unique.append(role)
    return unique


def _scope_instance(key: ScopeKey):
    model_class = get_scope_model(key[0])
    return model_class(id=key[1])


def get_object_ids_in_scope(
    scope_type, entry: ScopeEntry, memo: Optional[dict] = None
) -> Set[int]:
    """
    The ids of the objects of the scope type that are inside the scope entry.

    :param memo: Keeps the answers while the decisions for many operations of the same
        actor are computed, so that every scope is queried once per scope type.
    """

    memo_key = (scope_type.type, entry.key)
    if memo is not None and memo_key in memo:
        return memo[memo_key]

    scope = _scope_instance(entry.key)
    queryset = scope_type.get_base_queryset().filter(
        scope_type.get_filter_for_scopes([scope])
    )
    ids = set(queryset.values_list("id", flat=True))
    if memo is not None:
        memo[memo_key] = ids
    return ids


def compute_operation_decision(
    workspace_roles: WorkspaceRoles,
    operation_name: str,
    use_object_scope: bool = False,
    memo: Optional[dict] = None,
) -> Tuple[bool, Set[int]]:
    """
    Computes how the operation is answered for the objects of its scope type: the
    answer that holds by default, and the ids of the objects where the answer is the
    opposite because of a role on something lower in the hierarchy.

    :param use_object_scope: Whether the objects of the operation, instead of its
        context, are what the result is for. This is what listing needs.
    """

    from .constants import OPERATION_ALIASES

    operation_type = operation_type_registry.get(operation_name)
    operation_name = OPERATION_ALIASES.get(operation_name, operation_name)
    scope_type = (
        operation_type.object_scope
        if use_object_scope
        else operation_type.context_scope
    )
    read_only = role_cache.by_uid(get_read_only_role_uid())
    read_only_operations = read_only.operations if read_only else frozenset()

    workspace_entry = workspace_roles.workspace_entry
    default = operation_name in workspace_entry.operations
    key_type = get_key_type(scope_type)

    if workspace_roles.is_admin:
        return default, set()

    if key_type == WORKSPACE_SCOPE:
        has_scoped_access = bool(workspace_roles.readable_ancestor_keys())
        if not default and operation_name in read_only_operations and has_scoped_access:
            default = True
        return default, set()

    exceptions: Set[int] = set()
    for entry in workspace_roles.sorted_scoped_entries():
        allowed = operation_name in entry.operations
        if entry.key[0] == key_type:
            object_ids = {entry.key[1]}
        else:
            entry_scope_type = object_scope_type_registry.get(entry.key[0])
            if not object_scope_type_registry.scope_type_includes_scope_type(
                entry_scope_type, scope_type
            ) and not (
                # A restricted view role applies to the fields of its table.
                key_type == "database_field" and entry.key[0] == "database_view"
            ):
                continue
            object_ids = get_object_ids_in_scope(scope_type, entry, memo)
        if allowed != default:
            exceptions |= object_ids
        else:
            exceptions -= object_ids

    if operation_name in read_only_operations:
        for ancestor in workspace_roles.readable_ancestor_keys():
            if ancestor[0] == key_type and ancestor[0] != WORKSPACE_SCOPE:
                if default:
                    exceptions.discard(ancestor[1])
                else:
                    exceptions.add(ancestor[1])

    return default, exceptions


def get_workspace_role_uids_of_team_assignments(
    workspace: Workspace, team_ids: Iterable[int]
) -> Dict[int, Optional[str]]:
    """
    :return: The uid of the workspace role of each team, None when it has none.
    """

    team_type = ContentType.objects.get_for_model(Team)
    workspace_type = ContentType.objects.get_for_model(Workspace)
    roles = dict(
        RoleAssignment.objects.filter(
            workspace=workspace,
            subject_type=team_type,
            subject_id__in=list(team_ids),
            scope_type=workspace_type,
            scope_id=workspace.id,
        ).values_list("subject_id", "role__uid")
    )
    return {team_id: roles.get(team_id) for team_id in team_ids}
