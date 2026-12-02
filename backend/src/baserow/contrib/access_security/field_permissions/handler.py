from typing import Any, Dict, List, Optional

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from baserow.contrib.database.fields.models import Field
from baserow.core.cache import local_cache
from baserow.core.handler import CoreHandler
from baserow.core.models import Workspace
from baserow.core.registries import subject_type_registry
from baserow.core.subject_options import SubjectOptionsHandler
from baserow.core.subjects import UserSubjectType

from ..models import FieldPermissions, FieldPermissionsSubject
from .constants import ALL_ROLES, ROLE_CUSTOM, ROLE_EDITOR, SUBJECT_TYPES
from .exceptions import SubjectNotExist, SubjectUnsupported
from .operations import (
    ReadFieldPermissionsOperationType,
    UpdateFieldPermissionsOperationType,
)
from .permission_manager import WRITE, WriteFieldValuesPermissionManagerType
from .signals import field_permissions_updated

Subjects = List[Dict[str, Any]]


class FieldPermissionsHandler:
    @classmethod
    def _workspace(cls, field: Field) -> Workspace:
        return field.table.database.workspace

    @classmethod
    def _load_subjects(
        cls, workspace: Workspace, pairs, only_in_workspace: bool = True
    ) -> list:
        """
        :param pairs: (subject type, subject id) pairs.
        :return: The subject instances of the pairs, without the ones that don't exist
            or, by default, aren't part of the workspace.
        """

        subjects = []
        for subject_type_name in {subject_type for subject_type, _ in pairs}:
            ids = [i for subject_type, i in pairs if subject_type == subject_type_name]
            subject_type = subject_type_registry.get(subject_type_name)
            found = list(
                subject_type.get_queryset(include_trash=True).filter(id__in=ids)
            )
            if only_in_workspace and found:
                in_workspace = subject_type.are_in_workspace(
                    found, workspace, include_trash=False
                )
                found = [s for s, ok in zip(found, in_workspace, strict=True) if ok]
            subjects.extend(found)
        return subjects

    @classmethod
    def _get_stored_pairs(cls, field: Field) -> set:
        return set(
            FieldPermissionsSubject.objects.filter(field=field).values_list(
                "subject_type", "subject_id"
            )
        )

    @classmethod
    def _serialize_subjects(cls, field: Field) -> Subjects:
        workspace = cls._workspace(field)
        pairs = cls._get_stored_pairs(field)
        subjects = cls._load_subjects(workspace, list(pairs))
        return sorted(
            (
                {
                    "subject_id": subject.id,
                    "subject_type": subject_type_registry.get_by_model(subject).type,
                    "subject": subject,
                }
                for subject in subjects
            ),
            key=lambda s: (s["subject_type"], s["subject_id"]),
        )

    @classmethod
    def get_field_permissions(cls, user: AbstractUser, field: Field) -> dict:
        """
        :return: The restriction of the field. A field without a row has the default
            editor role and can be used in forms.
        """

        workspace = cls._workspace(field)
        CoreHandler().check_permissions(
            user,
            ReadFieldPermissionsOperationType.type,
            workspace=workspace,
            context=field,
        )

        permission = FieldPermissions.objects.filter(field=field).first()
        if permission is None:
            return {
                "field": field,
                "role": ROLE_EDITOR,
                "allow_in_forms": True,
                "subjects": [],
            }
        subjects = (
            cls._serialize_subjects(field) if permission.role == ROLE_CUSTOM else []
        )
        return {
            "field": field,
            "role": permission.role,
            "allow_in_forms": permission.allow_in_forms,
            "subjects": subjects,
        }

    @classmethod
    def _resolve_subjects(cls, workspace: Workspace, subjects: Subjects) -> set:
        """
        :raises SubjectUnsupported: For a type that can't be selected.
        :raises SubjectNotExist: For a subject that doesn't exist or isn't part of
            the workspace.
        :return: The (type, id) pairs of the validated subjects.
        """

        pairs = set()
        for subject in subjects:
            if subject["subject_type"] not in SUBJECT_TYPES:
                raise SubjectUnsupported()
            pairs.add((subject["subject_type"], subject["subject_id"]))
        found = {
            (subject_type_registry.get_by_model(s).type, s.id)
            for s in cls._load_subjects(workspace, list(pairs))
        }
        if pairs - found:
            raise SubjectNotExist()
        return pairs

    @classmethod
    def _sync_subjects(cls, field: Field, role: str, subjects: Optional[Subjects]):
        workspace = cls._workspace(field)
        if role != ROLE_CUSTOM:
            FieldPermissionsSubject.objects.filter(field=field).delete()
            return
        if subjects is None:
            return
        wanted = cls._resolve_subjects(workspace, subjects)
        stored = cls._get_stored_pairs(field)
        visible = {
            (subject_type_registry.get_by_model(s).type, s.id)
            for s in cls._load_subjects(workspace, list(stored))
        }
        # Subjects that left the workspace are not shown, so they are kept as they
        # are instead of being dropped by a save that never listed them.
        to_delete = (stored & visible) - wanted
        for subject_type, subject_id in to_delete:
            FieldPermissionsSubject.objects.filter(
                field=field, subject_type=subject_type, subject_id=subject_id
            ).delete()
        FieldPermissionsSubject.objects.bulk_create(
            [
                FieldPermissionsSubject(
                    field=field, subject_type=subject_type, subject_id=subject_id
                )
                for subject_type, subject_id in wanted - stored
            ]
        )

    @classmethod
    @transaction.atomic
    def update_field_permissions(
        cls,
        user: AbstractUser,
        field: Field,
        role: str,
        allow_in_forms: bool = False,
        subjects: Optional[Subjects] = None,
    ) -> dict:
        """
        Sets who can write the field.

        :param subjects: The subjects of the custom role as dicts with `subject_type`
            and `subject_id`. None keeps the current ones.
        :raises ValueError: For an unknown role.
        """

        if role not in ALL_ROLES:
            raise ValueError(f"Unknown role {role}.")

        workspace = cls._workspace(field)
        CoreHandler().check_permissions(
            user,
            UpdateFieldPermissionsOperationType.type,
            workspace=workspace,
            context=field,
        )

        cls._sync_subjects(field, role, subjects)
        if role == ROLE_EDITOR:
            FieldPermissions.objects.filter(field=field).delete()
            allow_in_forms = True
        else:
            FieldPermissions.objects.update_or_create(
                field=field,
                defaults={"role": role, "allow_in_forms": allow_in_forms},
            )

        local_cache.clear()
        can_write = (
            field.id
            not in (
                WriteFieldValuesPermissionManagerType().get_permissions_object(
                    user, workspace
                )[WRITE]["exceptions"]
            )
        )
        field_permissions_updated.send(
            cls,
            user=user,
            workspace=workspace,
            field=field,
            role=role,
            allow_in_forms=allow_in_forms,
        )
        return {
            "user": user,
            "field": field,
            "role": role,
            "allow_in_forms": allow_in_forms,
            "can_write_values": can_write,
            "subjects": cls._serialize_subjects(field) if role == ROLE_CUSTOM else [],
        }

    @classmethod
    def get_subject_options(
        cls,
        workspace: Workspace,
        search: str = "",
        exclude_user_ids: Optional[List[int]] = None,
    ):
        """
        :return: A queryset of the people that can be selected for a field.
        """

        return SubjectOptionsHandler.get_options(
            workspace,
            search=search,
            subject_types=set(SUBJECT_TYPES),
            exclude_ids={UserSubjectType.type: exclude_user_ids or []},
            order_by=("subject_name", "subject_type", "subject_id"),
        )
