from django.apps import AppConfig


class AccessSecurityConfig(AppConfig):
    name = "baserow.contrib.access_security"
    label = "access_security"

    def ready(self):
        from baserow.core.action.registries import action_type_registry
        from baserow.core.jobs.registries import job_type_registry
        from baserow.core.permission_manager import BasicPermissionManagerType
        from baserow.core.registries import (
            operation_type_registry,
            permission_manager_type_registry,
            plugin_registry,
        )

        from .audit_log import receivers as audit_log_receivers  # noqa: F401
        from .audit_log.job_types import AuditLogExportJobType
        from .audit_log.operations import ListWorkspaceAuditLogEntriesOperationType
        from .field_permissions import signals  # noqa: F401
        from .field_permissions.actions import UpdateFieldPermissionsActionType
        from .field_permissions.operations import (
            ReadFieldPermissionsOperationType,
            UpdateFieldPermissionsOperationType,
        )
        from .field_permissions.permission_manager import (
            WriteFieldValuesPermissionManagerType,
        )
        from .mcp_tools import register_mcp_tools
        from .plugins import AccessSecurityPlugin

        plugin_registry.register(AccessSecurityPlugin())

        admin_only = BasicPermissionManagerType.ADMIN_ONLY_OPERATIONS
        for operation_type in (
            UpdateFieldPermissionsOperationType,
            ReadFieldPermissionsOperationType,
            ListWorkspaceAuditLogEntriesOperationType,
        ):
            operation_type_registry.register(operation_type())
            # Reserved for the admins of the workspace.
            if operation_type.type not in admin_only:
                admin_only.append(operation_type.type)

        permission_manager_type_registry.register(
            WriteFieldValuesPermissionManagerType()
        )
        action_type_registry.register(UpdateFieldPermissionsActionType())
        job_type_registry.register(AuditLogExportJobType())
        register_mcp_tools()
