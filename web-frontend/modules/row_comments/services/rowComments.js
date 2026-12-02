const viewParams = (viewId) => (viewId ? { view: viewId } : {})

export default (client) => {
  return {
    fetchAll({ tableId, rowId, limit = 50, offset = 0, viewId = null }) {
      return client.get(`/row_comments/${tableId}/${rowId}/`, {
        params: { limit, offset, ...viewParams(viewId) },
      })
    },
    create({ tableId, rowId, message, viewId = null }) {
      return client.post(
        `/row_comments/${tableId}/${rowId}/`,
        { message },
        { params: viewParams(viewId) }
      )
    },
    update({ tableId, commentId, message, viewId = null }) {
      return client.patch(
        `/row_comments/${tableId}/comment/${commentId}/`,
        { message },
        { params: viewParams(viewId) }
      )
    },
    delete({ tableId, commentId, viewId = null }) {
      return client.delete(`/row_comments/${tableId}/comment/${commentId}/`, {
        params: viewParams(viewId),
      })
    },
    updateNotificationMode({ tableId, rowId, mode, viewId = null }) {
      return client.put(
        `/row_comments/${tableId}/${rowId}/notification-mode/`,
        { mode },
        { params: viewParams(viewId) }
      )
    },
  }
}
