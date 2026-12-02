from django.apps import AppConfig


class DataSyncTypesConfig(AppConfig):
    name = "baserow.contrib.data_sync_types"
    label = "data_sync_types"

    def ready(self):
        from baserow.contrib.database.data_sync.registries import (
            data_sync_type_registry,
            two_way_sync_strategy_type_registry,
        )
        from baserow.core.action.registries import action_type_registry
        from baserow.core.notifications.registries import notification_type_registry
        from baserow.core.registries import plugin_registry

        from .actions import UpdatePeriodicDataSyncIntervalActionType
        from .github import GitHubIssuesDataSyncType
        from .gitlab import GitLabIssuesDataSyncType
        from .hubspot import HubSpotContactsDataSyncType
        from .jira import JiraIssuesDataSyncType
        from .local_baserow import LocalBaserowTableDataSyncType
        from .notification_types import (
            PeriodicDataSyncDeactivatedNotificationType,
            TwoWaySyncDeactivatedNotificationType,
            TwoWaySyncUpdateFailedNotificationType,
        )
        from .plugins import DataSyncTypesPlugin
        from .postgresql import TwoWayPostgreSQLDataSyncType
        from .strategies import RealtimePushTwoWaySyncStrategy

        plugin_registry.register(DataSyncTypesPlugin())

        # The PostgreSQL type of the core is replaced by the one that supports the
        # two-way sync.
        data_sync_type_registry.unregister("postgresql")
        data_sync_type_registry.register(TwoWayPostgreSQLDataSyncType())
        data_sync_type_registry.register(LocalBaserowTableDataSyncType())
        data_sync_type_registry.register(JiraIssuesDataSyncType())
        data_sync_type_registry.register(GitHubIssuesDataSyncType())
        data_sync_type_registry.register(GitLabIssuesDataSyncType())
        data_sync_type_registry.register(HubSpotContactsDataSyncType())

        two_way_sync_strategy_type_registry.register(RealtimePushTwoWaySyncStrategy())

        action_type_registry.register(UpdatePeriodicDataSyncIntervalActionType())

        notification_type_registry.register(
            PeriodicDataSyncDeactivatedNotificationType()
        )
        notification_type_registry.register(TwoWaySyncUpdateFailedNotificationType())
        notification_type_registry.register(TwoWaySyncDeactivatedNotificationType())

        # Imported for its side effect: registering the periodic celery task.
        from . import tasks  # noqa: F401
