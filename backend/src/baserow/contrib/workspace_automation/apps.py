from django.apps import AppConfig


class WorkspaceAutomationConfig(AppConfig):
    name = "baserow.contrib.workspace_automation"
    label = "workspace_automation"

    def ready(self):
        from baserow.core.action.registries import action_type_registry
        from baserow.core.jobs.registries import job_type_registry
        from baserow.core.mcp.registries import mcp_tool_registry
        from baserow.core.notifications.registries import notification_type_registry
        from baserow.core.permission_manager import BasicPermissionManagerType
        from baserow.core.registries import operation_type_registry, plugin_registry

        from .mcp import MCP_TOOL_TYPES
        from .plugins import WorkspaceAutomationPlugin
        from .scanner.actions import (
            CreateDataScanActionType,
            DeleteDataScanActionType,
            UpdateDataScanActionType,
        )
        from .scanner.job_types import DataScanResultExportJobType
        from .scanner.notification_types import DataScanNewResultsNotificationType
        from .snapshots.actions import (
            CreateApplicationAutomaticSnapshotScheduleActionType,
            CreateWorkspaceAutomaticSnapshotScheduleActionType,
            DeleteApplicationAutomaticSnapshotScheduleActionType,
            DeleteWorkspaceAutomaticSnapshotScheduleActionType,
            UpdateApplicationAutomaticSnapshotScheduleActionType,
            UpdateWorkspaceAutomaticSnapshotScheduleActionType,
        )
        from .snapshots.notification_types import (
            AutomaticSnapshotFailedNotificationType,
        )
        from .snapshots.operations import (
            ReadApplicationAutomaticSnapshotScheduleOperationType,
            ReadWorkspaceAutomaticSnapshotScheduleOperationType,
            UpdateApplicationAutomaticSnapshotScheduleOperationType,
            UpdateWorkspaceAutomaticSnapshotScheduleOperationType,
        )

        plugin_registry.register(WorkspaceAutomationPlugin())

        snapshot_operation_types = [
            ReadWorkspaceAutomaticSnapshotScheduleOperationType,
            UpdateWorkspaceAutomaticSnapshotScheduleOperationType,
            ReadApplicationAutomaticSnapshotScheduleOperationType,
            UpdateApplicationAutomaticSnapshotScheduleOperationType,
        ]
        for operation_type in snapshot_operation_types:
            operation_type_registry.register(operation_type())
            # Managing the schedules is reserved for the admins of the workspace.
            admin_only = BasicPermissionManagerType.ADMIN_ONLY_OPERATIONS
            if operation_type.type not in admin_only:
                admin_only.append(operation_type.type)

        for action_type in (
            CreateWorkspaceAutomaticSnapshotScheduleActionType,
            UpdateWorkspaceAutomaticSnapshotScheduleActionType,
            DeleteWorkspaceAutomaticSnapshotScheduleActionType,
            CreateApplicationAutomaticSnapshotScheduleActionType,
            UpdateApplicationAutomaticSnapshotScheduleActionType,
            DeleteApplicationAutomaticSnapshotScheduleActionType,
        ):
            action_type_registry.register(action_type())

        notification_type_registry.register(AutomaticSnapshotFailedNotificationType())

        for action_type in (
            CreateDataScanActionType,
            UpdateDataScanActionType,
            DeleteDataScanActionType,
        ):
            action_type_registry.register(action_type())

        notification_type_registry.register(DataScanNewResultsNotificationType())
        job_type_registry.register(DataScanResultExportJobType())

        for mcp_tool_type in MCP_TOOL_TYPES:
            mcp_tool_registry.register(mcp_tool_type())
