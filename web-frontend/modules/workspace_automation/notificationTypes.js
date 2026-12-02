import { NotificationType } from '@baserow/modules/core/notificationTypes'
import NotificationImgIcon from '@baserow/modules/core/components/notifications/NotificationImgIcon'
import BaserowIcon from '@baserow/modules/core/static/img/logoOnly.svg?url'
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
