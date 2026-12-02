"""
The roles shipped with Baserow and the cache of the roles that the permission manager
reads. Roles are strictly nested: every role holds the operations of the role below it.
"""

from typing import Dict, Iterable, List, Optional, Set

from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

from baserow.core.models import Operation
from baserow.core.registries import operation_type_registry

from .constants import (
    ADMIN_ROLE_UID,
    BUILDER_ROLE_UID,
    COMMENTER_ROLE_UID,
    EDITOR_ROLE_UID,
    FIELD_PERMISSION_EDITOR_ROLE_UID,
    MEMBER_ROLE_ALIAS,
    NO_ACCESS_ROLE_UID,
    NO_ROLE_LOW_PRIORITY_ROLE_UID,
    READ_ONLY_ROLE_UID,
    VIEWER_ROLE_UID,
)
from .models import Role
from .role_operations import (
    ADMIN_OPERATIONS,
    BUILDER_OPERATIONS,
    COMMENTER_OPERATIONS,
    EDITOR_OPERATIONS,
    READ_ONLY_OPERATIONS,
    VIEWER_OPERATIONS,
)

# Roles that can only be told apart by the operations they hold, from low to high.
HIERARCHY = [
    (NO_ACCESS_ROLE_UID, []),
    (READ_ONLY_ROLE_UID, READ_ONLY_OPERATIONS),
    (VIEWER_ROLE_UID, VIEWER_OPERATIONS),
    (COMMENTER_ROLE_UID, COMMENTER_OPERATIONS),
    (EDITOR_ROLE_UID, EDITOR_OPERATIONS),
    (BUILDER_ROLE_UID, BUILDER_OPERATIONS),
    (ADMIN_ROLE_UID, ADMIN_OPERATIONS),
]

HIDDEN_ROLE_UIDS = {READ_ONLY_ROLE_UID, FIELD_PERMISSION_EDITOR_ROLE_UID}

# Operations of other apps that the roles hold, whatever the registry contains. The
# operations that aren't registered are left out when the roles are synchronized.
EXTRA_OPERATIONS_PER_ROLE = {
    EDITOR_ROLE_UID: ["agent_application.continue_triggered_conversation"],
}

PERSONAL_VIEW_OPERATION = "database.table.create_and_use_personal_view"

ROLE_ALIASES = {MEMBER_ROLE_ALIAS: BUILDER_ROLE_UID}


def get_personal_view_lowest_role_uid() -> str:
    """
    :return: The uid of the lowest role that may use personal views, as configured
        with `BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED`.
    :raises ImproperlyConfigured: When the setting isn't the uid of a role.
    """

    from baserow.contrib.view_features.permission_manager import (
        get_personal_view_lowest_role_allowed,
    )

    uid = str(get_personal_view_lowest_role_allowed()).strip().upper()
    allowed = {
        ADMIN_ROLE_UID,
        BUILDER_ROLE_UID,
        EDITOR_ROLE_UID,
        COMMENTER_ROLE_UID,
        VIEWER_ROLE_UID,
        NO_ACCESS_ROLE_UID,
        NO_ROLE_LOW_PRIORITY_ROLE_UID,
    }
    if uid not in allowed:
        raise ImproperlyConfigured(
            "BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED must be one of "
            f"{', '.join(sorted(allowed))}, got {uid!r}."
        )
    return uid


def get_operations_per_role() -> Dict[str, List[str]]:
    """
    :return: For each shipped role, the names of the operations it holds that are
        registered in this instance. The personal view operation follows the
        configured lowest role.
    """

    registered = {
        operation_type.type for operation_type in operation_type_registry.get_all()
    }

    personal_view_role = get_personal_view_lowest_role_uid()
    uid_chain = [uid for uid, _ in HIERARCHY]
    if personal_view_role == NO_ROLE_LOW_PRIORITY_ROLE_UID:
        # "No role" holds nothing by itself: everyone who has a role can then do it.
        personal_view_role = NO_ACCESS_ROLE_UID

    result: Dict[str, List[str]] = {}
    cumulative: List[str] = []
    for uid, introduced in HIERARCHY:
        cumulative = cumulative + [
            name
            for name in [*introduced, *EXTRA_OPERATIONS_PER_ROLE.get(uid, [])]
            if name in registered and name not in cumulative
        ]
        if (
            PERSONAL_VIEW_OPERATION in registered
            and uid_chain.index(uid) >= uid_chain.index(personal_view_role)
            and PERSONAL_VIEW_OPERATION not in cumulative
        ):
            cumulative.append(PERSONAL_VIEW_OPERATION)
        result[uid] = list(cumulative)

    # Markers without operations of their own.
    result[NO_ROLE_LOW_PRIORITY_ROLE_UID] = []
    result[FIELD_PERMISSION_EDITOR_ROLE_UID] = []
    return result


@transaction.atomic
def sync_default_roles() -> None:
    """
    Creates or updates the roles that ship with Baserow so that each holds exactly the
    operations defined in code, and creates the missing `Operation` rows.
    """

    operations_per_role = get_operations_per_role()
    needed_names = {name for names in operations_per_role.values() for name in names}
    existing = dict(
        Operation.objects.filter(name__in=needed_names).values_list("name", "id")
    )
    missing = needed_names - set(existing)
    if missing:
        Operation.objects.bulk_create(
            [Operation(name=name) for name in missing], ignore_conflicts=True
        )
        existing = dict(
            Operation.objects.filter(name__in=needed_names).values_list("name", "id")
        )

    for uid, names in operations_per_role.items():
        role, _ = Role.objects.update_or_create(
            uid=uid,
            defaults={
                "name": f"role.{uid}",
                "default": True,
                "hidden": uid in HIDDEN_ROLE_UIDS,
            },
        )
        wanted_ids = {existing[name] for name in names}
        current_ids = set(role.operations.values_list("id", flat=True))
        if wanted_ids - current_ids:
            role.operations.add(*(wanted_ids - current_ids))
        if current_ids - wanted_ids:
            role.operations.remove(*(current_ids - wanted_ids))

    clear_role_cache()


class RoleCache:
    """
    Keeps the roles with the names of their operations in memory, looked up by uid and
    by id. The roles only change when they are synchronized.
    """

    def __init__(self):
        self.clear()

    def clear(self):
        self._by_uid: Optional[Dict[str, "CachedRole"]] = None
        self._by_id: Dict[int, "CachedRole"] = {}

    def _load(self):
        by_uid = {}
        by_id = {}
        for role in Role.objects.prefetch_related("operations"):
            cached = CachedRole(
                id=role.id,
                uid=role.uid,
                name=role.name,
                hidden=role.hidden,
                workspace_id=role.workspace_id,
                operations=frozenset(op.name for op in role.operations.all()),
            )
            by_uid[role.uid] = cached
            by_id[role.id] = cached
        self._by_uid = by_uid
        self._by_id = by_id

    def by_uid(self, uid: str) -> Optional["CachedRole"]:
        if self._by_uid is None or uid not in self._by_uid:
            self._load()
        return self._by_uid.get(uid)

    def by_id(self, role_id: int) -> Optional["CachedRole"]:
        if self._by_uid is None or role_id not in self._by_id:
            self._load()
        return self._by_id.get(role_id)

    def all(self) -> List["CachedRole"]:
        if self._by_uid is None:
            self._load()
        return list(self._by_uid.values())


class CachedRole:
    """An immutable view of a role, safe to share between requests."""

    __slots__ = ("id", "uid", "name", "hidden", "workspace_id", "operations")

    def __init__(self, id, uid, name, hidden, workspace_id, operations):
        self.id = id
        self.uid = uid
        self.name = name
        self.hidden = hidden
        self.workspace_id = workspace_id
        self.operations = operations

    def __repr__(self):
        return f"<CachedRole {self.uid}>"

    def __hash__(self):
        return hash(self.id)

    def __eq__(self, other):
        return isinstance(other, CachedRole) and other.id == self.id


role_cache = RoleCache()


def clear_role_cache():
    role_cache.clear()


def union_operations(roles: Iterable[CachedRole]) -> Set[str]:
    operations: Set[str] = set()
    for role in roles:
        operations |= role.operations
    return operations
