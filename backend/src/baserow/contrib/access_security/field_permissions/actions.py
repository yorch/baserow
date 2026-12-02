import dataclasses
from typing import Any, Dict, List, Optional

from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext_lazy as _

from baserow.contrib.database.action.scopes import (
    TABLE_ACTION_CONTEXT,
    TableActionScopeType,
)
from baserow.contrib.database.fields.models import Field
from baserow.core.action.models import Action
from baserow.core.action.registries import (
    ActionScopeStr,
    ActionTypeDescription,
    UndoableActionType,
)

from ..models import FieldPermissions
from .constants import ROLE_EDITOR
from .handler import FieldPermissionsHandler


class UpdateFieldPermissionsActionType(UndoableActionType):
    type = "update_field_permissions"
    description = ActionTypeDescription(
        _("Update field permissions"),
        _(
            'Field "%(field_name)s" (%(field_id)s): permissions updated to role '
            '"%(role)s" and "allow in forms" set to "%(allow_in_forms)s"'
        ),
        TABLE_ACTION_CONTEXT,
    )

    @dataclasses.dataclass
    class Params:
        table_id: int
        table_name: str
        database_id: int
        database_name: str
        field_id: int
        field_name: str
        role: str
        allow_in_forms: bool
        original_role: str
        original_allow_in_forms: bool
        subjects: List[Dict[str, Any]]
        original_subjects: List[Dict[str, Any]]

    @classmethod
    def do(
        cls,
        user: AbstractUser,
        field: Field,
        role: str,
        allow_in_forms: bool = False,
        subjects: Optional[List[Dict[str, Any]]] = None,
    ) -> dict:
        # Locked, so two concurrent updates can't snapshot the same original.
        field = Field.objects.select_for_update(of=("self",)).get(id=field.id)
        original = FieldPermissions.objects.filter(field=field).first()
        original_role = original.role if original else ROLE_EDITOR
        original_allow = original.allow_in_forms if original else True
        original_subjects = cls._stored_subjects(field)

        result = FieldPermissionsHandler.update_field_permissions(
            user, field, role, allow_in_forms, subjects
        )

        table = field.table
        cls.register_action(
            user,
            cls.Params(
                table.id,
                table.name,
                table.database_id,
                table.database.name,
                field.id,
                field.name,
                result["role"],
                result["allow_in_forms"],
                original_role,
                original_allow,
                cls._stored_subjects(field),
                original_subjects,
            ),
            cls.scope(table.id),
            table.database.workspace,
        )
        return result

    @staticmethod
    def _stored_subjects(field: Field) -> List[Dict[str, Any]]:
        from ..models import FieldPermissionsSubject

        return [
            {"subject_type": subject_type, "subject_id": subject_id}
            for subject_type, subject_id in FieldPermissionsSubject.objects.filter(
                field=field
            )
            .order_by("subject_type", "subject_id")
            .values_list("subject_type", "subject_id")
        ]

    @classmethod
    def scope(cls, table_id: int) -> ActionScopeStr:
        return TableActionScopeType.value(table_id)

    @classmethod
    def _apply(cls, user: AbstractUser, params: Params, undo: bool):
        field = Field.objects.get(id=params.field_id)
        role = params.original_role if undo else params.role
        allow = params.original_allow_in_forms if undo else params.allow_in_forms
        subjects = params.original_subjects if undo else params.subjects
        FieldPermissionsHandler.update_field_permissions(
            user, field, role, allow, subjects
        )

    @classmethod
    def undo(cls, user: AbstractUser, params: Params, action_being_undone: Action):
        cls._apply(user, params, undo=True)

    @classmethod
    def redo(cls, user: AbstractUser, params: Params, action_being_redone: Action):
        cls._apply(user, params, undo=False)
