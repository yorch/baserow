import { RowModalSidebarType } from '@baserow/modules/database/rowModalSidebarTypes'
import RowCommentsSidebar from '@baserow/modules/row_comments/components/row_comments/RowCommentsSidebar.vue'
import RowEditModalCommentNotificationMode from '@baserow/modules/row_comments/components/row_comments/RowEditModalCommentNotificationMode.vue'

export class CommentsRowModalSidebarType extends RowModalSidebarType {
  static getType() {
    return 'comments'
  }

  getName() {
    return this.app.$i18n.t('rowCommentSidebar.name')
  }

  getComponent() {
    return RowCommentsSidebar
  }

  isDeactivated(database, table, readOnly, view) {
    const workspaceId = database.workspace.id
    const canListOnTable = this.app.$hasPermission(
      'database.table.list_comments',
      table,
      workspaceId
    )
    const canListOnView =
      view != null &&
      this.app.$hasPermission(
        'database.table.view.list_comments',
        view,
        workspaceId
      )
    return !(canListOnTable || canListOnView)
  }

  isSelectedByDefault(database) {
    return true
  }

  getOrder() {
    return 0
  }

  /**
   * The bell to choose the notification mode is only useful when the row has
   * metadata, so not for a row that isn't created yet.
   */
  getActionComponent(row) {
    return row?._?.metadata ? RowEditModalCommentNotificationMode : null
  }
}
