import { NotificationType } from '@baserow/modules/core/notificationTypes'
import NotificationSenderInitialsIcon from '@baserow/modules/core/components/notifications/NotificationSenderInitialsIcon'
import RowCommentMentionNotification from '@baserow/modules/row_comments/components/row_comments/RowCommentMentionNotification.vue'
import RowCommentNotification from '@baserow/modules/row_comments/components/row_comments/RowCommentNotification.vue'
import { tableRouteResetViewIfNeeded } from '@baserow/modules/database/utils/routing'

class RowCommentBaseNotificationType extends NotificationType {
  getIconComponent() {
    return NotificationSenderInitialsIcon
  }

  getRoute(notificationData) {
    return tableRouteResetViewIfNeeded(this.app.$router, {
      databaseId: notificationData.database_id,
      tableId: notificationData.table_id,
      rowId: notificationData.row_id,
    })
  }
}

export class RowCommentMentionNotificationType extends RowCommentBaseNotificationType {
  static getType() {
    return 'row_comment_mention'
  }

  getContentComponent() {
    return RowCommentMentionNotification
  }
}

export class RowCommentNotificationType extends RowCommentBaseNotificationType {
  static getType() {
    return 'row_comment'
  }

  getContentComponent() {
    return RowCommentNotification
  }
}
