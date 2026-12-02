import { NotificationType } from '@baserow/modules/core/notificationTypes'
import NotificationImgIcon from '@baserow/modules/core/components/notifications/NotificationImgIcon'
import BaserowIcon from '@baserow/modules/core/static/img/logoOnly.svg?url'
import { tableRouteResetViewIfNeeded } from '@baserow/modules/database/utils/routing'
import PeriodicDataSyncDeactivatedNotification from '@baserow/modules/data_sync_types/components/notifications/PeriodicDataSyncDeactivatedNotification'
import TwoWaySyncUpdateFailedNotification from '@baserow/modules/data_sync_types/components/notifications/TwoWaySyncUpdateFailedNotification'
import TwoWaySyncDeactivatedNotification from '@baserow/modules/data_sync_types/components/notifications/TwoWaySyncDeactivatedNotification'

class DataSyncNotificationType extends NotificationType {
  getIconComponent() {
    return NotificationImgIcon
  }

  getIconComponentProps() {
    return { icon: BaserowIcon }
  }

  getRoute(notificationData) {
    return tableRouteResetViewIfNeeded(this.app.$router, {
      databaseId: notificationData.database_id,
      tableId: notificationData.table_id,
    })
  }
}

export class PeriodicDataSyncDeactivatedNotificationType extends DataSyncNotificationType {
  static getType() {
    return 'periodic_data_sync_deactivated'
  }

  getContentComponent() {
    return PeriodicDataSyncDeactivatedNotification
  }
}

export class TwoWaySyncUpdateFailedNotificationType extends DataSyncNotificationType {
  static getType() {
    return 'two_way_sync_update_failed'
  }

  getContentComponent() {
    return TwoWaySyncUpdateFailedNotification
  }
}

export class TwoWaySyncDeactivatedNotificationType extends DataSyncNotificationType {
  static getType() {
    return 'two_way_sync_deactivated'
  }

  getContentComponent() {
    return TwoWaySyncDeactivatedNotification
  }
}
