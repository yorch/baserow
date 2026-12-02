import { defineNuxtPlugin } from '#app'
import { WorkspaceAutomationPlugin } from '@baserow/modules/workspace_automation/plugins'
import { DataScannerAdminType } from '@baserow/modules/workspace_automation/adminTypes'
import {
  AutomaticSnapshotFailedNotificationType,
  DataScanNewResultsNotificationType,
} from '@baserow/modules/workspace_automation/notificationTypes'

export default defineNuxtPlugin({
  name: 'workspace_automation',
  dependsOn: ['core'],
  setup(nuxtApp) {
    const { $registry } = nuxtApp
    const context = { app: nuxtApp }

    $registry.register('plugin', new WorkspaceAutomationPlugin(context))
    $registry.register(
      'notification',
      new AutomaticSnapshotFailedNotificationType(context)
    )
    $registry.register(
      'notification',
      new DataScanNewResultsNotificationType(context)
    )
    $registry.register('admin', new DataScannerAdminType(context))
  },
})
