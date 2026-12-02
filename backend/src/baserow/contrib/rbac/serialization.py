from typing import Any, Dict, Optional

from django.contrib.contenttypes.models import ContentType

from baserow.core.models import Application, Workspace
from baserow.core.registries import (
    ImportExportConfig,
    SerializationProcessorType,
    subject_type_registry,
)

from .handler import NewRoleAssignment, RoleAssignmentHandler
from .models import Role, RoleAssignment
from .roles import role_cache


def _is_supported_scope(scope) -> bool:
    from baserow.contrib.database.table.models import Table
    from baserow.contrib.database.views.models import View

    return isinstance(scope, (Application, Table, View))


class RoleAssignmentSerializationProcessorType(SerializationProcessorType):
    """
    Keeps the roles given on an application, table or view when it is duplicated or
    restored in its own workspace. A copy in another workspace can't map the
    subjects, so nothing is exported then.
    """

    type = "role_assignment_serialization_processors"

    @classmethod
    def export_serialized(
        cls,
        workspace: Workspace,
        scope,
        import_export_config: ImportExportConfig,
    ) -> Optional[Dict[str, Any]]:
        if not import_export_config.include_permission_data:
            return None
        if workspace is None or not _is_supported_scope(scope):
            return None
        handler = RoleAssignmentHandler()
        if handler.get_scope_workspace(scope) != workspace:
            return None

        scope_type = handler._scope_content_type(scope)
        return {
            "role_assignments": [
                {
                    "subject_id": subject_id,
                    "subject_type_id": subject_type_id,
                    "role_id": role_id,
                }
                for subject_id, subject_type_id, role_id in RoleAssignment.objects.filter(
                    scope_type=scope_type, scope_id=scope.id, workspace=workspace
                ).values_list("subject_id", "subject_type_id", "role_id")
            ]
        }

    @classmethod
    def import_serialized(
        cls,
        workspace: Workspace,
        scope,
        serialized_scope: dict,
        import_export_config: ImportExportConfig,
    ):
        if not import_export_config.include_permission_data:
            return
        serialized_assignments = serialized_scope.get("role_assignments")
        if not serialized_assignments or not _is_supported_scope(scope):
            return
        handler = RoleAssignmentHandler()
        scope_workspace = handler.get_scope_workspace(scope)
        if scope_workspace is None or (workspace and scope_workspace != workspace):
            return

        new_assignments = []
        for serialized in serialized_assignments:
            try:
                model_class = ContentType.objects.get_for_id(
                    serialized["subject_type_id"]
                ).model_class()
                subject = model_class._default_manager.filter(
                    id=serialized["subject_id"]
                ).first()
                role_row = Role.objects.filter(id=serialized["role_id"]).first()
                if subject is None or role_row is None:
                    continue
                role = role_cache.by_uid(role_row.uid)
                subject_type = subject_type_registry.get_by_model(subject)
            except Exception:  # noqa: BLE001
                continue
            if not subject_type.are_in_workspace([subject], scope_workspace)[0]:
                continue
            new_assignments.append(NewRoleAssignment(subject, role, scope))
        if new_assignments:
            handler.assign_role_batch(
                scope_workspace, new_assignments, send_signals=False
            )
