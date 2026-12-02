from collections import defaultdict
from typing import Dict, Optional, Set, Tuple

from django.contrib.auth.models import AnonymousUser

from baserow.contrib.database.fields.operations import (
    SubmitAnonymousFieldValuesOperationType,
    WriteFieldValuesOperationType,
)
from baserow.contrib.database.table.handler import TableHandler
from baserow.core.exceptions import PermissionDenied
from baserow.core.registries import PermissionManagerType, subject_type_registry
from baserow.core.subjects import AnonymousUserSubjectType, UserSubjectType

from ..models import FieldPermissions, FieldPermissionsSubject
from .constants import (
    ALLOWED_ROLES_MAP,
    ROLE_CUSTOM,
    ROLE_EDITOR,
    ROLE_NOBODY,
)
from .role_resolution import get_role_levels

WRITE = WriteFieldValuesOperationType.type
SUBMIT = SubmitAnonymousFieldValuesOperationType.type

__all__ = ["ALLOWED_ROLES_MAP", "WriteFieldValuesPermissionManagerType"]


def _is_anonymous(actor) -> bool:
    return isinstance(actor, AnonymousUser) or not getattr(
        actor, "is_authenticated", False
    )


class WriteFieldValuesPermissionManagerType(PermissionManagerType):
    """
    Lets an admin restrict who can write the values of a field. Reading is never
    affected. A field without a restriction is left to the other managers.
    """

    type = "write_field_values"
    supported_actor_types = [UserSubjectType.type, AnonymousUserSubjectType.type]

    def _get_subjects(self, field_ids) -> Dict[int, Set[Tuple[str, int]]]:
        subjects = defaultdict(set)
        for (
            field_id,
            subject_type,
            subject_id,
        ) in FieldPermissionsSubject.objects.filter(field_id__in=field_ids).values_list(
            "field_id", "subject_type", "subject_id"
        ):
            subjects[field_id].add((subject_type, subject_id))
        return subjects

    def _can_write(self, actor, permission: FieldPermissions, levels, subjects) -> bool:
        """
        :param levels: The role levels of the actor, empty for anonymous actors.
        :param subjects: The (type, id) pairs selected by a custom role.
        """

        role = permission.role
        if role == ROLE_NOBODY or _is_anonymous(actor):
            return False
        if role == ROLE_CUSTOM:
            # Being selected grants nothing, the actor must be able to edit anyway.
            return (
                UserSubjectType.type,
                actor.id,
            ) in subjects and ROLE_EDITOR in levels
        return bool(ALLOWED_ROLES_MAP[role] & levels)

    def check_multiple_permissions(self, checks, workspace=None, include_trash=False):
        relevant = [
            check
            for check in checks
            if check.operation_name in (WRITE, SUBMIT) and check.context is not None
        ]
        if not relevant:
            return {}
        if workspace is None:
            return {check: True for check in relevant}

        field_ids = {check.context.id for check in relevant}
        permissions = {
            permission.field_id: permission
            for permission in FieldPermissions.objects.filter(field_id__in=field_ids)
        }
        subjects = self._get_subjects(
            [
                field_id
                for field_id, permission in permissions.items()
                if permission.role == ROLE_CUSTOM
            ]
        )
        # The roles can differ per table, so the levels are looked up per field.
        users = {
            check.actor
            for check in relevant
            if check.operation_name == WRITE and not _is_anonymous(check.actor)
        }
        levels_per_field = {}
        for check in relevant:
            if check.operation_name == WRITE and check.context.id not in (
                levels_per_field
            ):
                levels_per_field[check.context.id] = get_role_levels(
                    users, workspace, include_trash=include_trash, context=check.context
                )

        result = {}
        for check in relevant:
            permission = permissions.get(check.context.id)
            anonymous = _is_anonymous(check.actor)
            if check.operation_name == SUBMIT:
                if permission is None or permission.allow_in_forms:
                    if anonymous:
                        result[check] = True
                else:
                    result[check] = PermissionDenied()
            elif permission is not None:
                allowed = self._can_write(
                    check.actor,
                    permission,
                    levels_per_field[check.context.id].get(check.actor.id, set())
                    if not anonymous
                    else set(),
                    subjects.get(permission.field_id, set()),
                )
                result[check] = True if allowed else PermissionDenied()
            # Without a restriction the other managers decide.
        return result

    def get_permissions_object(self, actor, workspace=None):
        if workspace is None or _is_anonymous(actor):
            return None

        subject_type = subject_type_registry.get_by_model(actor)
        if actor.id not in subject_type.get_workspace_role_uids([actor], workspace):
            # Not part of the workspace, the other managers refuse everything. A
            # member without a workspace role can still have roles on tables.
            return None

        tables = TableHandler().list_workspace_tables(actor, workspace)
        permissions = list(
            FieldPermissions.objects.filter(
                field__table__in=tables, field__trashed=False
            ).select_related("field__table__database__workspace")
        )
        subjects = self._get_subjects(
            [p.field_id for p in permissions if p.role == ROLE_CUSTOM]
        )

        unwritable = []
        not_in_forms = []
        for permission in permissions:
            if not permission.allow_in_forms:
                not_in_forms.append(permission.field_id)
            # With roles on tables the levels depend on the table of the field.
            levels = get_role_levels([actor], workspace, context=permission.field)[
                actor.id
            ]
            if not self._can_write(
                actor, permission, levels, subjects.get(permission.field_id, set())
            ):
                unwritable.append(permission.field_id)
        return {
            WRITE: {"default": True, "exceptions": sorted(unwritable)},
            SUBMIT: {"default": True, "exceptions": sorted(not_in_forms)},
        }

    def filter_queryset(
        self,
        actor,
        operation_name,
        queryset,
        workspace=None,
    ) -> Optional[tuple]:
        if operation_name != SUBMIT:
            return None
        # Fields without a restriction have no row and stay in.
        return queryset.exclude(permission__allow_in_forms=False), True
