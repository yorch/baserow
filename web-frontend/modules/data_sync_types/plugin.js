import {
  JiraIssuesDataSyncType,
  GitHubIssuesDataSyncType,
  GitLabIssuesDataSyncType,
  HubSpotContactsDataSyncType,
  LocalBaserowTableDataSyncType,
  RealtimePushPostgreSQLDataSyncType,
} from '@baserow/modules/data_sync_types/dataSyncTypes'
import { RealtimePushTwoWaySyncStrategyType } from '@baserow/modules/data_sync_types/twoWaySyncStrategyTypes'
import { PeriodicIntervalFieldsConfigureDataSyncType } from '@baserow/modules/data_sync_types/configureDataSyncTypes'
import {
  PeriodicDataSyncDeactivatedNotificationType,
  TwoWaySyncUpdateFailedNotificationType,
  TwoWaySyncDeactivatedNotificationType,
} from '@baserow/modules/data_sync_types/notificationTypes'

export default defineNuxtPlugin({
  name: 'data_sync_types',
  dependsOn: ['core', 'database'],
  setup(nuxtApp) {
    const { $registry } = nuxtApp
    const context = { app: nuxtApp }

    $registry.register('dataSync', new LocalBaserowTableDataSyncType(context))
    $registry.register('dataSync', new JiraIssuesDataSyncType(context))
    $registry.register('dataSync', new GitHubIssuesDataSyncType(context))
    $registry.register('dataSync', new GitLabIssuesDataSyncType(context))
    $registry.register('dataSync', new HubSpotContactsDataSyncType(context))

    // Replaces the PostgreSQL type of the database module with one that supports
    // the two-way sync.
    $registry.unregister('dataSync', 'postgresql')
    $registry.register(
      'dataSync',
      new RealtimePushPostgreSQLDataSyncType(context)
    )

    $registry.register(
      'twoWaySyncStrategy',
      new RealtimePushTwoWaySyncStrategyType(context)
    )

    $registry.register(
      'configureDataSync',
      new PeriodicIntervalFieldsConfigureDataSyncType(context)
    )

    $registry.register(
      'notification',
      new PeriodicDataSyncDeactivatedNotificationType(context)
    )
    $registry.register(
      'notification',
      new TwoWaySyncUpdateFailedNotificationType(context)
    )
    $registry.register(
      'notification',
      new TwoWaySyncDeactivatedNotificationType(context)
    )
  },
})
