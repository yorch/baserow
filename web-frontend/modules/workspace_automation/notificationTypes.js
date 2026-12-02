import { NotificationType } from '@baserow/modules/core/notificationTypes'
import NotificationImgIcon from '@baserow/modules/core/components/notifications/NotificationImgIcon'
import BaserowIcon from '@baserow/modules/core/static/img/logoOnly.svg?url'
import DataScanNewResultsNotification from '@baserow/modules/workspace_automation/components/notifications/DataScanNewResultsNotification'
import AutomaticSnapshotFailedNotification from '@baserow/modules/workspace_automation/components/notifications/AutomaticSnapshotFailedNotification'

export class AutomaticSnapshotFailedNotificationType extends NotificationType {
  static getType() {
    return 'automatic_snapshot_failed'
  }

  getIconComponent() {
    return NotificationImgIcon
  }

  getIconComponentProps() {
    return { icon: BaserowIcon }
  }

  getContentComponent() {
    return AutomaticSnapshotFailedNotification
  }
}

export class DataScanNewResultsNotificationType extends NotificationType {
  static getType() {
    return 'data_scan_new_results'
  }

  getIconComponent() {
    return NotificationImgIcon
  }

  getIconComponentProps() {
    return { icon: BaserowIcon }
  }

  getContentComponent() {
    return DataScanNewResultsNotification
  }

  getRoute(notificationData) {
    return {
      name: 'admin-data-scanner-results',
      query: {
        scan_id: notificationData.scan_id,
        scan_name: notificationData.scan_name,
      },
    }
  }
}
