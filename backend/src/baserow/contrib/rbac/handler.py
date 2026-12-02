"""
The role assignments: giving subjects roles on the workspace, an application, a table or
a view, and reading who has access to what.

How the roles of an actor are resolved, for an object of a workspace:

1. The role on the closest scope that includes the object wins: the object itself, its
   table, application or the workspace. Without any, the actor has no access.
2. On one scope the role of the actor beats the roles of their teams.
3. Without a role of their own on a scope, the roles of all the teams of the actor on
   it apply together and the operations of the roles are united. On the workspace the
   teams only count for actors whose own role is "No role".
4. An actor whose own role on a scope is admin stays admin on everything inside it.
5. Having a role on something inside an object makes the object readable (the "read
   only" role), so that it stays navigable.
"""

import dataclasses
from typing import Dict, Iterable, List, Optional, Tuple

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q

from baserow.core.handler import CoreHandler
from baserow.core.models import Application, Workspace, WorkspaceUser
from baserow.core.registries import (
    object_scope_type_registry,
    subject_type_registry,
)

from .constants import (
    ADMIN_ROLE_UID,
    RESTRICTED_VIEW_OWNERSHIP_TYPE,
    USER_SUBJECT_TYPE,
    get_allowed_subject_types_by_priority,
    get_no_access_role_uid,
    get_no_role_low_priority_role_uid,
    get_role_assignable_object_map,
)
from .exceptions import (
    CannotAssignRoleToSelf,
    DuplicateRoleAssignments,
    RoleNotExist,
    ScopeNotExist,
    SubjectNotExist,
    SubjectUnsupported,
)
from .models import RoleAssignment, Team
from .resolution import (
    WORKSPACE_SCOPE,
    clear_resolution_cache,
    get_context_chain,
    get_key_type,
    get_role_with_fallback,
    get_scope_key,
    load_workspace_roles,
)
from .roles import CachedRole, role_cache
from .signals import (
    role_assignment_created,
    role_assignment_deleted,
    role_assignment_updated,
)

User = get_user_model()


@dataclasses.dataclass
class NewRoleAssignment:
    subject: object
    role: Optional[CachedRole]
    scope: object


@dataclasses.dataclass
class EffectiveAccess:
    subject: object
    role: CachedRole
    source_scope_key: Tuple[str, int]
    teams: List[Team]


@dataclasses.dataclass
class SubjectRoleAssignment:
    role_assignment: RoleAssignment
    scope: object
    parent_scopes: List[object]
    locked_by: Optional[object]


class RoleAssignmentHandler:
    # ----------------------------------------------------------------------------
    # Roles

    def get_role_by_uid(self, uid: str, use_fallback: bool = False) -> CachedRole:
        """
        :param uid: The uid of the role. `MEMBER` is an alias of the builder role.
        :param use_fallback: Return the role without access instead of raising when the
            role doesn't exist.
        :raises RoleNotExist: When there is no such role.
        """

        if use_fallback:
            return get_role_with_fallback(uid)
        role = role_cache.by_uid("BUILDER" if uid == "MEMBER" else uid)
        if role is None:
            raise RoleNotExist(f"The role {uid} does not exist.")
        return role

    def get_role_by_id(self, role_id: int) -> CachedRole:
        role = role_cache.by_id(role_id)
        if role is None:
            raise RoleNotExist(f"The role with id {role_id} does not exist.")
        return role

    def get_assignable_role_by_uid(
        self, uid: str, workspace: Optional[Workspace] = None
    ) -> CachedRole:
        """
        :raises RoleNotExist: When the role doesn't exist, is hidden or only exists
            in another workspace.
        """

        role = self.get_role_by_uid(uid)
        if role.hidden or (
            workspace is not None
            and role.workspace_id is not None
            and role.workspace_id != workspace.id
        ):
            raise RoleNotExist(f"The role {uid} does not exist.")
        return role

    def ensure_role_in_workspace(self, role: CachedRole, workspace: Workspace) -> None:
        """
        :raises RoleNotExist: When the role is hidden or belongs to another workspace.
        """

        self.get_assignable_role_by_uid(role.uid, workspace)

    # ----------------------------------------------------------------------------
    # Scopes

    def get_scope_type_name(self, scope) -> str:
        return get_scope_key(scope)[0]

    def is_role_assignable_scope(self, scope) -> bool:
        """Whether the scope is of a type that can get roles and holds user data."""

        if get_scope_key(scope)[0] not in get_role_assignable_object_map():
            return False
        if isinstance(scope, Application):
            specific = scope.specific
            return specific.get_type().is_user_managed
        return True

    def get_scope(self, workspace: Workspace, scope_type_name: str, scope_id: int):
        """
        Returns the object of the workspace the type and id point at.

        :raises ScopeNotExist: When the type can't get roles, or the object doesn't
            exist, is trashed or belongs to another workspace.
        """

        from baserow.contrib.database.table.models import Table
        from baserow.contrib.database.views.models import View

        if scope_type_name not in get_role_assignable_object_map():
            raise ScopeNotExist(f"{scope_type_name} can't get roles.")

        scope = None
        if scope_type_name == WORKSPACE_SCOPE:
            scope = workspace if scope_id == workspace.id else None
        elif scope_type_name == "application":
            scope = Application.objects.filter(id=scope_id, workspace=workspace).first()
        elif scope_type_name == "database_table":
            scope = Table.objects.filter(
                id=scope_id, database__workspace=workspace, database__trashed=False
            ).first()
        elif scope_type_name == "database_view":
            scope = View.objects.filter(
                id=scope_id,
                table__database__workspace=workspace,
                table__database__trashed=False,
                table__trashed=False,
            ).first()
        if scope is None or not self.is_role_assignable_scope(scope):
            raise ScopeNotExist(
                f"The scope {scope_type_name} {scope_id} doesn't exist."
            )
        return scope

    def is_view_role_supported(self, view) -> bool:
        """Roles on views only exist for the views that are restricted."""

        return view.ownership_type == RESTRICTED_VIEW_OWNERSHIP_TYPE

    def is_scope_supported_for_invitations(self, scope) -> bool:
        key_type = get_scope_key(scope)[0]
        if key_type == WORKSPACE_SCOPE:
            return False
        if key_type == "database_view":
            return self.is_view_role_supported(scope)
        return True

    def get_scope_workspace(self, scope) -> Optional[Workspace]:
        root = scope
        while root is not None and not isinstance(root, Workspace):
            root = root.get_parent()
        return root

    def is_scope_trashed(self, scope) -> bool:
        """Whether the scope or one of the objects above it is trashed."""

        obj = scope
        while obj is not None:
            if getattr(obj, "trashed", False):
                return True
            obj = obj.get_parent()
        return False

    def get_scope_operation_name(self, scope, kind: str) -> str:
        """
        :param kind: `read` or `update`.
        """

        read, update = get_role_assignable_object_map()[get_scope_key(scope)[0]]
        return read if kind.lower() == "read" else update

    def check_scope_permission(self, user, workspace, scope, kind: str) -> None:
        CoreHandler().check_permissions(
            user,
            self.get_scope_operation_name(scope, kind),
            workspace=workspace,
            context=scope,
        )

    # ----------------------------------------------------------------------------
    # Assigning

    def _subject_content_type(self, subject) -> ContentType:
        return ContentType.objects.get_for_model(subject, for_concrete_model=True)

    def _scope_content_type(self, scope) -> ContentType:
        """The content type of the base model of the scope."""

        key_type = get_scope_key(scope)[0]
        model_class = object_scope_type_registry.get(key_type).model_class
        return ContentType.objects.get_for_model(model_class)

    def _subject_type_name_of_content_type(self, content_type: ContentType) -> str:
        return subject_type_registry.get_by_model(content_type.model_class()).type

    def _scope_type_name_of_content_type(self, content_type: ContentType) -> str:
        return get_key_type(
            object_scope_type_registry.get_by_model(content_type.model_class())
        )

    def _subject_content_type_for_subject_type(self, subject_type) -> ContentType:
        return ContentType.objects.get_for_model(subject_type.model_class)

    def get_role_assignment_queryset(self, workspace: Workspace, scope=None):
        queryset = RoleAssignment.objects.filter(workspace=workspace)
        if scope is not None:
            queryset = queryset.filter(
                scope_type=self._scope_content_type(scope), scope_id=scope.id
            )
        return queryset.select_related("role", "subject_type", "scope_type")

    def assign_role(
        self,
        subject,
        workspace: Workspace,
        role: Optional[CachedRole] = None,
        scope=None,
        send_signals: bool = True,
    ) -> Optional[RoleAssignment]:
        """
        Gives the subject the role on the scope, or removes their role when no role is
        given. No permission is checked.

        :return: The assignment. For a person or an identity on the workspace, which
            keeps the role on their membership, an unsaved one. None when removed.
        """

        scope = scope if scope is not None else workspace
        subject_type = subject_type_registry.get_by_model(subject)
        is_workspace_scope = isinstance(scope, Workspace)

        if subject_type.has_direct_workspace_roles and is_workspace_scope:
            return self._store_workspace_role(subject, workspace, role, send_signals)

        if role is None:
            return self.remove_role(subject, workspace, scope, send_signals)

        content_type = self._subject_content_type(subject)
        scope_type = self._scope_content_type(scope)
        assignment, created = RoleAssignment.objects.update_or_create(
            subject_type=content_type,
            subject_id=subject.id,
            scope_type=scope_type,
            scope_id=scope.id,
            defaults={"role_id": role.id, "workspace": workspace},
        )
        clear_resolution_cache()
        if send_signals:
            signal = role_assignment_created if created else role_assignment_updated
            signal.send(
                self, role_assignment=assignment, subject=subject, workspace=workspace
            )
        return assignment

    def remove_role(
        self, subject, workspace: Workspace, scope=None, send_signals: bool = True
    ) -> None:
        scope = scope if scope is not None else workspace
        subject_type = subject_type_registry.get_by_model(subject)
        if subject_type.has_direct_workspace_roles and isinstance(scope, Workspace):
            self._store_workspace_role(subject, workspace, None, send_signals)
            return None

        assignments = list(
            RoleAssignment.objects.filter(
                workspace=workspace,
                subject_type=self._subject_content_type(subject),
                subject_id=subject.id,
                scope_type=self._scope_content_type(scope),
                scope_id=scope.id,
            )
        )
        for assignment in assignments:
            assignment.delete()
        clear_resolution_cache()
        if assignments and send_signals:
            role_assignment_deleted.send(
                self,
                role_assignment=assignments[0],
                subject=subject,
                workspace=workspace,
            )
        return None

    def _store_workspace_role(
        self, subject, workspace, role: Optional[CachedRole], send_signals: bool
    ) -> RoleAssignment:
        subject_type = subject_type_registry.get_by_model(subject)
        role_uid = role.uid if role is not None else get_no_access_role_uid()
        # Rows left over by an older storage are ignored when reading, drop them.
        RoleAssignment.objects.filter(
            workspace=workspace,
            subject_type=self._subject_content_type(subject),
            subject_id=subject.id,
            scope_type=ContentType.objects.get_for_model(Workspace),
            scope_id=workspace.id,
        ).delete()
        subject_type.set_workspace_role_uid(
            subject, workspace, role_uid, send_signals=send_signals
        )
        clear_resolution_cache()
        return RoleAssignment(
            subject_type=self._subject_content_type(subject),
            subject_id=subject.id,
            role_id=(role or self.get_role_by_uid(role_uid)).id,
            workspace=workspace,
            scope_type=ContentType.objects.get_for_model(Workspace),
            scope_id=workspace.id,
        )

    def get_subject_type_name(self, subject) -> str:
        return subject_type_registry.get_by_model(subject).type

    def get_current_role_uid(self, subject, workspace: Workspace, scope=None):
        """
        :return: The uid of the role the subject has on the scope itself, None when
            it has none there.
        """

        scope = scope if scope is not None else workspace
        subject_type = subject_type_registry.get_by_model(subject)
        if subject_type.has_direct_workspace_roles and isinstance(scope, Workspace):
            role_uids = subject_type.get_workspace_role_uids([subject], workspace)
            uid = (role_uids or {}).get(subject.id)
            return get_role_with_fallback(uid).uid if uid else None
        assignment = (
            RoleAssignment.objects.filter(
                workspace=workspace,
                subject_type=self._subject_content_type(subject),
                subject_id=subject.id,
                scope_type=self._scope_content_type(scope),
                scope_id=scope.id,
            )
            .select_related("role")
            .first()
        )
        return assignment.role.uid if assignment else None

    def assign_role_batch(
        self,
        workspace: Workspace,
        new_role_assignments: Iterable[NewRoleAssignment],
        send_signals: bool = True,
    ) -> List[Optional[RoleAssignment]]:
        with transaction.atomic():
            return [
                self.assign_role(
                    item.subject,
                    workspace,
                    item.role,
                    item.scope,
                    send_signals=send_signals,
                )
                for item in new_role_assignments
            ]

    def assign_role_batch_for_user(
        self,
        user,
        workspace: Workspace,
        new_role_assignments: List[NewRoleAssignment],
        check_role_permissions: bool = True,
    ) -> List[Optional[RoleAssignment]]:
        """
        Validates and applies role assignments on behalf of the user.

        :raises CannotAssignRoleToSelf: If one of the subjects is the user.
        :raises SubjectUnsupported: If a subject can't hold roles.
        :raises SubjectNotExist: If a subject isn't part of the workspace.
        :raises ScopeNotExist: If a scope can't get roles or isn't in the workspace.
        :raises PermissionException: If the user may not change the roles on a scope.
        :raises DuplicateRoleAssignments: If a subject gets two roles on one scope.
        """

        allowed_types = get_allowed_subject_types_by_priority()
        seen = {}
        duplicates = []
        for index, item in enumerate(new_role_assignments):
            subject_type = subject_type_registry.get_by_model(item.subject)
            if subject_type.type == USER_SUBJECT_TYPE and item.subject.id == user.id:
                raise CannotAssignRoleToSelf()
            if subject_type.type not in allowed_types:
                raise SubjectUnsupported(subject_type.type)
            key = (
                subject_type.type,
                item.subject.id,
                get_scope_key(item.scope),
            )
            if key in seen:
                duplicates.append(index)
            seen[key] = index
        if duplicates:
            raise DuplicateRoleAssignments(duplicates)

        subjects_by_type: Dict[str, list] = {}
        for item in new_role_assignments:
            subjects_by_type.setdefault(
                subject_type_registry.get_by_model(item.subject).type, []
            ).append(item.subject)
        for type_name, subjects in subjects_by_type.items():
            in_workspace = subject_type_registry.get(type_name).are_in_workspace(
                subjects, workspace
            )
            if not all(in_workspace):
                raise SubjectNotExist()

        scopes = {}
        for item in new_role_assignments:
            scope = item.scope
            key = get_scope_key(scope)
            if isinstance(scope, Workspace):
                if scope.id != workspace.id:
                    raise ScopeNotExist()
            elif not (
                self.get_scope_workspace(scope) == workspace
                and self.is_role_assignable_scope(scope)
            ):
                raise ScopeNotExist()
            if key[0] == "database_view" and not self.is_view_role_supported(scope):
                raise ScopeNotExist()
            if item.role is not None:
                self.ensure_role_in_workspace(item.role, workspace)
            if (
                item.role is not None
                and not isinstance(scope, Workspace)
                and item.role.uid == get_no_role_low_priority_role_uid()
            ):
                raise RoleNotExist("This role only exists on the workspace.")
            scopes[key] = scope

        if check_role_permissions:
            for scope in scopes.values():
                self.check_scope_permission(user, workspace, scope, "UPDATE")

        return self.assign_role_batch(workspace, new_role_assignments)

    # ----------------------------------------------------------------------------
    # Reading

    def get_role_assignments(self, workspace: Workspace, scope) -> List[RoleAssignment]:
        """
        The role assignments on the scope. For the workspace, the roles of the people
        and the identities, which live on their membership, are included as unsaved
        assignments.
        """

        trashed_subjects = subject_type_registry.get_trashed_subjects_q()
        queryset = self.get_role_assignment_queryset(workspace, scope)
        if trashed_subjects:
            queryset = queryset.exclude(trashed_subjects)
        assignments = list(queryset)
        workspace_roles = []

        if isinstance(scope, Workspace):
            user_type = ContentType.objects.get_for_model(User)
            # Rows of people stored by an older version don't count.
            assignments = [a for a in assignments if a.subject_type_id != user_type.id]
            memberships = WorkspaceUser.objects_and_identities.filter(
                workspace=workspace, user__profile__trashed=False
            ).select_related("user")
            for membership in memberships:
                role = get_role_with_fallback(membership.permissions)
                workspace_roles.append(
                    RoleAssignment(
                        subject_type=user_type,
                        subject_id=membership.user_id,
                        role_id=role.id,
                        workspace=workspace,
                        scope_type=ContentType.objects.get_for_model(Workspace),
                        scope_id=workspace.id,
                    )
                )
        return [*workspace_roles, *assignments]

    def get_effective_access(
        self, workspace: Workspace, scope, subjects: Optional[list] = None
    ) -> List[EffectiveAccess]:
        """
        Who has access to the scope and with which role: for every person and identity
        of the workspace the role of the closest scope that includes it, the one with
        the most operations when teams give several. People that only reach the scope
        by holding a role on something inside it, or that have no access, are left out.
        """

        if subjects is None:
            subjects = subject_type_registry.get(
                USER_SUBJECT_TYPE
            ).get_workspace_subjects(workspace)
        no_access = get_no_access_role_uid()
        chain = get_context_chain(scope)

        result = []
        for subject in subjects:
            workspace_roles = load_workspace_roles(subject, [workspace.id])[
                workspace.id
            ]
            entry = next(
                (
                    workspace_roles.entries[k]
                    for k in chain
                    if k in workspace_roles.entries
                ),
                None,
            )
            if entry is None:
                continue
            roles = [role for role in entry.roles if role.uid != no_access]
            if not roles:
                continue
            role = max(roles, key=lambda r: (len(r.operations), r.id))
            teams = []
            if not entry.own:
                team_ids = [t for t, r in entry.team_roles if r.id == role.id]
                teams = list(
                    Team.objects.filter(id__in=team_ids).order_by("name", "id")
                )
            result.append(EffectiveAccess(subject, role, entry.key, teams))
        return result

    def get_visible_effective_access_team_ids(
        self, user, workspace: Workspace, effective_access: List[EffectiveAccess]
    ) -> set:
        """The ids of the teams whose members the user may list."""

        from baserow.core.types import PermissionCheck

        from .operations import ListTeamSubjectsOperationType

        teams = {team.id: team for access in effective_access for team in access.teams}
        if not teams:
            return set()
        checks = [
            PermissionCheck(user, ListTeamSubjectsOperationType.type, team)
            for team in teams.values()
        ]
        results = CoreHandler().check_multiple_permissions(checks, workspace=workspace)
        return {
            check.context.id for check, allowed in results.items() if allowed is True
        }

    def get_subject_role_assignments(
        self, user, workspace: Workspace, subjects: list
    ) -> Dict[Tuple[str, int], List[SubjectRoleAssignment]]:
        """
        The roles of the subjects on applications, tables and restricted views that
        the user may read, with the objects above each and whether something locks the
        role (an administrator can't be restricted).
        """

        from baserow.contrib.database.table.models import Table
        from baserow.contrib.database.views.models import View
        from baserow.core.types import PermissionCheck

        if not subjects:
            return {}

        workspace_type = ContentType.objects.get_for_model(Workspace)
        content_types = {
            self._subject_content_type(s).id: self._subject_content_type(s)
            for s in subjects
        }
        subject_filter = Q()
        for subject in subjects:
            subject_filter |= Q(
                subject_type=self._subject_content_type(subject), subject_id=subject.id
            )
        assignments = [
            a
            for a in RoleAssignment.objects.filter(subject_filter, workspace=workspace)
            .exclude(scope_type=workspace_type)
            .select_related("role", "scope_type")
            if a.role.uid
            not in (get_no_role_low_priority_role_uid(), "FIELD_PERMISSION_EDITOR")
        ]

        ids_per_type: Dict[str, set] = {}
        for assignment in assignments:
            model_class = assignment.scope_type.model_class()
            for name in get_role_assignable_object_map():
                base = object_scope_type_registry.get(name).model_class
                if model_class is not None and issubclass(model_class, base):
                    ids_per_type.setdefault(name, set()).add(assignment.scope_id)
        applications = {
            a.id: a
            for a in Application.objects.filter(
                id__in=ids_per_type.get("application", ()), workspace=workspace
            )
        }
        tables = {
            t.id: t
            for t in Table.objects.filter(
                id__in=ids_per_type.get("database_table", ()),
                database__workspace=workspace,
                database__trashed=False,
            ).select_related("database")
        }
        views = {
            v.id: v
            for v in View.objects.filter(
                id__in=ids_per_type.get("database_view", ()),
                table__database__workspace=workspace,
                table__database__trashed=False,
                table__trashed=False,
            ).select_related("table__database")
            if self.is_view_role_supported(v)
        }
        scope_objects = (
            {("application", i): o for i, o in applications.items()}
            | {("database_table", i): o for i, o in tables.items()}
            | {("database_view", i): o for i, o in views.items()}
        )

        entries = []
        for assignment in assignments:
            model_class = assignment.scope_type.model_class()
            key = next(
                (
                    (name, assignment.scope_id)
                    for name in get_role_assignable_object_map()
                    if model_class is not None
                    and issubclass(
                        model_class, object_scope_type_registry.get(name).model_class
                    )
                ),
                None,
            )
            scope = scope_objects.get(key)
            if scope is None:
                continue
            entries.append((assignment, scope))

        # Only the scopes whose roles the user may read.
        checks = {
            scope: PermissionCheck(
                user, self.get_scope_operation_name(scope, "READ"), scope
            )
            for _, scope in entries
        }
        permitted = CoreHandler().check_multiple_permissions(
            list(checks.values()), workspace=workspace
        )

        admin_scopes: Dict[Tuple[str, int], set] = {}
        for assignment in assignments:
            if assignment.role.uid == ADMIN_ROLE_UID:
                admin_scopes.setdefault(
                    (assignment.subject_type_id, assignment.subject_id), set()
                ).add((assignment.scope_type_id, assignment.scope_id))

        stored_admins = set(
            WorkspaceUser.objects_and_identities.filter(
                workspace=workspace,
                permissions=ADMIN_ROLE_UID,
                user_id__in=[s.id for s in subjects],
            ).values_list("user_id", flat=True)
        )

        result: Dict[Tuple[str, int], List[SubjectRoleAssignment]] = {}
        for assignment, scope in entries:
            if permitted.get(checks[scope]) is not True:
                continue
            subject_content_type = content_types[assignment.subject_type_id]
            subject_key = (
                subject_content_type.model_class().__name__,
                assignment.subject_id,
            )
            parents = self._get_parent_scopes(scope)
            locked_by = None
            is_user = subject_content_type.model_class() is User
            if is_user and assignment.subject_id in stored_admins:
                locked_by = workspace
            elif is_user:
                own_admin = admin_scopes.get(
                    (assignment.subject_type_id, assignment.subject_id), set()
                )
                for parent in parents:
                    parent_type = self._scope_content_type(parent)
                    if (parent_type.id, parent.id) in own_admin:
                        locked_by = parent
                        break
            result.setdefault(subject_key, []).append(
                SubjectRoleAssignment(assignment, scope, parents, locked_by)
            )

        def sort_key(item: SubjectRoleAssignment):
            return [p.name.lower() for p in [*item.parent_scopes, item.scope]]

        for items in result.values():
            items.sort(key=sort_key)
        return result

    def _get_parent_scopes(self, scope) -> list:
        """The scopes above the scope, outermost first, without the workspace."""

        parents = []
        parent = scope.get_parent()
        while parent is not None and not isinstance(parent, Workspace):
            parents.insert(0, parent)
            parent = parent.get_parent()
        return parents

    def count_subject_role_assignments(
        self, user, workspace: Workspace, subjects: list
    ) -> Dict[Tuple[str, int], int]:
        return {
            key: len(items)
            for key, items in self.get_subject_role_assignments(
                user, workspace, subjects
            ).items()
        }

    def get_highest_role_per_user(
        self, workspace: Workspace, users: list
    ) -> Dict[int, str]:
        """
        The role with the most operations that each user holds on the workspace or on
        something inside it, through their own roles and their teams.
        """

        result = {}
        for user in users:
            workspace_roles = load_workspace_roles(user, [workspace.id])[workspace.id]
            roles = [r for e in workspace_roles.entries.values() for r in e.roles]
            if not roles:
                continue
            best = max(roles, key=lambda r: (len(r.operations), r.id))
            result[user.id] = best.uid
        return result
