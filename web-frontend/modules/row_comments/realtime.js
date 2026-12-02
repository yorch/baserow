/**
 * Registers the real time events of the row comments. The events carry the
 * serialized comment, or for the notification mode the table, row and mode.
 */
export const registerRealtimeEvents = (realtime) => {
  realtime.registerEvent('row_comment_created', ({ store }, data) => {
    store.dispatch('row_comments/forceCreate', { comment: data.row_comment })
  })

  realtime.registerEvent('row_comment_updated', ({ store }, data) => {
    store.dispatch('row_comments/forceUpdate', { comment: data.row_comment })
  })

  realtime.registerEvent('row_comment_deleted', ({ store }, data) => {
    store.dispatch('row_comments/forceUpdate', {
      comment: data.row_comment,
      flipped: true,
    })
  })

  realtime.registerEvent('row_comment_restored', ({ store }, data) => {
    store.dispatch('row_comments/forceUpdate', {
      comment: data.row_comment,
      flipped: true,
    })
  })

  realtime.registerEvent(
    'row_comments_notification_mode_updated',
    ({ store }, data) => {
      store.dispatch('row_comments/forceUpdateNotificationMode', {
        tableId: data.table_id,
        rowId: data.row_id,
        mode: data.mode,
      })
    }
  )
}
