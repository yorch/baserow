import moment from '@baserow/modules/core/moment'
import RowCommentsService from '@baserow/modules/row_comments/services/rowComments'

export const COMMENT_COUNT_METADATA = 'row_comment_count'
export const NOTIFICATION_MODE_METADATA = 'row_comments_notification_mode'

const PAGE_SIZE = 50

export const state = () => ({
  comments: [],
  loading: false,
  loaded: false,
  // The number of comments of the server that are in the list.
  currentCount: 0,
  totalCount: 0,
  loadedRowId: null,
  loadedTableId: null,
  // Comments that are being created get a negative id until the server answers.
  nextTemporaryCommentId: -1,
})

export const mutations = {
  RESET_COMMENTS(state) {
    state.comments = []
    state.currentCount = 0
    state.totalCount = 0
  },
  ADD_COMMENTS(state, { comments }) {
    comments.forEach((comment) => {
      if (state.comments.some((existing) => existing.id === comment.id)) {
        return
      }
      state.comments.push(comment)
      state.currentCount += 1
    })
  },
  ADD_TEMPORARY_COMMENT(state, { comment }) {
    state.comments.push(comment)
    state.nextTemporaryCommentId -= 1
  },
  REPLACE_COMMENT(state, { id, comment }) {
    const index = state.comments.findIndex((c) => c.id === id)
    const alreadyThere = state.comments.some((c) => c.id === comment.id)
    if (index === -1) {
      return
    }
    if (alreadyThere && id !== comment.id) {
      // The realtime event arrived first, so only drop the temporary one.
      state.comments.splice(index, 1)
    } else {
      state.comments.splice(index, 1, comment)
    }
    if (id < 0) {
      state.currentCount += 1
      state.totalCount += 1
    }
  },
  REMOVE_COMMENT(state, { id }) {
    const index = state.comments.findIndex((c) => c.id === id)
    if (index !== -1) {
      state.comments.splice(index, 1)
    }
  },
  UPDATE_COMMENT(state, { id, values }) {
    const comment = state.comments.find((c) => c.id === id)
    if (comment) {
      Object.assign(comment, values)
    }
  },
  SET_LOADING(state, loading) {
    state.loading = loading
  },
  SET_LOADED(state, loaded) {
    state.loaded = loaded
  },
  SET_LOADED_TABLE_AND_ROW(state, { tableId, rowId }) {
    state.loadedTableId = tableId
    state.loadedRowId = rowId
  },
  SET_TOTAL_COUNT(state, totalCount) {
    state.totalCount = totalCount
  },
  INCREMENT_TOTAL_COUNT(state, delta) {
    state.totalCount += delta
  },
}

/**
 * Applies the update function to the metadata of the row in every view that is
 * open, and in the row modal for a row that is not in the buffer of a view.
 */
async function updateRowMetadata(
  store,
  { tableId, rowId, rowMetadataType, updateFunction }
) {
  const viewTypes = Object.values(store.$registry.getAll('view'))
  await Promise.all(
    viewTypes.map((viewType) =>
      viewType.rowMetadataUpdated(
        { store },
        tableId,
        rowId,
        rowMetadataType,
        updateFunction,
        'page/'
      )
    )
  )
  await store.dispatch(
    'rowModal/updateRowMetadata',
    { rowId, rowMetadataType, updateFunction },
    { root: true }
  )
}

const incrementCount = (delta) => (count) => {
  const next = (count || 0) + delta
  return next > 0 ? next : null
}

export const actions = {
  async fetchRowComments({ commit }, { tableId, rowId, viewId = null }) {
    commit('RESET_COMMENTS')
    commit('SET_LOADING', true)
    commit('SET_LOADED', false)
    try {
      const { data } = await RowCommentsService(this.$client).fetchAll({
        tableId,
        rowId,
        limit: PAGE_SIZE,
        viewId,
      })
      commit('ADD_COMMENTS', { comments: data.results })
      commit('SET_TOTAL_COUNT', data.count)
      commit('SET_LOADED_TABLE_AND_ROW', { tableId, rowId })
      commit('SET_LOADED', true)
    } finally {
      commit('SET_LOADING', false)
    }
  },
  async fetchNextSetOfComments(
    { commit, state },
    { tableId, rowId, viewId = null }
  ) {
    commit('SET_LOADING', true)
    try {
      const { data } = await RowCommentsService(this.$client).fetchAll({
        tableId,
        rowId,
        limit: PAGE_SIZE,
        offset: state.currentCount,
        viewId,
      })
      commit('ADD_COMMENTS', { comments: data.results })
      commit('SET_TOTAL_COUNT', data.count)
    } finally {
      commit('SET_LOADING', false)
    }
  },
  /**
   * Shows the comment right away, and replaces it with the one of the server.
   * The temporary comment is removed again, and the error thrown, when it fails.
   */
  async postComment(
    { commit, state, rootGetters, dispatch },
    { tableId, rowId, message, viewId = null }
  ) {
    const now = new Date().toISOString()
    const temporary = {
      id: state.nextTemporaryCommentId,
      user_id: rootGetters['auth/getUserId'],
      user_type: 'human',
      first_name: rootGetters['auth/getName'],
      table_id: tableId,
      row_id: rowId,
      message,
      created_on: now,
      updated_on: now,
      edited: false,
      trashed: false,
      isTemporary: true,
    }
    commit('ADD_TEMPORARY_COMMENT', { comment: temporary })
    try {
      const { data } = await RowCommentsService(this.$client).create({
        tableId,
        rowId,
        message,
        viewId,
      })
      commit('REPLACE_COMMENT', { id: temporary.id, comment: data })
      await updateRowMetadata(this, {
        tableId,
        rowId,
        rowMetadataType: COMMENT_COUNT_METADATA,
        updateFunction: incrementCount(1),
      })
      return data
    } catch (error) {
      commit('REMOVE_COMMENT', { id: temporary.id })
      throw error
    }
  },
  async updateComment(
    { commit, state },
    { tableId, comment, message, viewId = null }
  ) {
    const original = {
      message: comment.message,
      updated_on: comment.updated_on,
      edited: comment.edited,
    }
    commit('UPDATE_COMMENT', {
      id: comment.id,
      values: {
        message,
        updated_on: new Date().toISOString(),
        edited: true,
        isUpdating: true,
      },
    })
    try {
      const { data } = await RowCommentsService(this.$client).update({
        tableId,
        commentId: comment.id,
        message,
        viewId,
      })
      commit('UPDATE_COMMENT', {
        id: comment.id,
        values: { ...data, isUpdating: false },
      })
      return data
    } catch (error) {
      commit('UPDATE_COMMENT', {
        id: comment.id,
        values: { ...original, isUpdating: false },
      })
      throw error
    }
  },
  async deleteComment({ commit }, { tableId, comment, viewId = null }) {
    const original = { message: comment.message, trashed: comment.trashed }
    commit('UPDATE_COMMENT', {
      id: comment.id,
      values: { message: null, trashed: true, isDeleting: true },
    })
    const metadata = {
      tableId,
      rowId: comment.row_id,
      rowMetadataType: COMMENT_COUNT_METADATA,
    }
    await updateRowMetadata(this, {
      ...metadata,
      updateFunction: incrementCount(-1),
    })
    try {
      const { data } = await RowCommentsService(this.$client).delete({
        tableId,
        commentId: comment.id,
        viewId,
      })
      commit('UPDATE_COMMENT', {
        id: comment.id,
        values: { ...data, isDeleting: false },
      })
      return data
    } catch (error) {
      commit('UPDATE_COMMENT', {
        id: comment.id,
        values: { ...original, isDeleting: false },
      })
      await updateRowMetadata(this, {
        ...metadata,
        updateFunction: incrementCount(1),
      })
      throw error
    }
  },
  /**
   * Handles a comment created by someone else, or by this user in another tab.
   */
  async forceCreate({ commit, state }, { comment }) {
    if (
      state.loadedTableId === comment.table_id &&
      state.loadedRowId === comment.row_id
    ) {
      commit('ADD_COMMENTS', { comments: [comment] })
      commit('INCREMENT_TOTAL_COUNT', 1)
    }
    await updateRowMetadata(this, {
      tableId: comment.table_id,
      rowId: comment.row_id,
      rowMetadataType: COMMENT_COUNT_METADATA,
      updateFunction: incrementCount(1),
    })
  },
  /**
   * Handles an update, deletion or restoration of a comment. The count of the row
   * changes when the trashed flag flips.
   *
   * @param flipped True when the event is a deletion or a restoration, so the count
   *   is also adjusted for a comment that isn't in the list.
   */
  async forceUpdate({ commit, state }, { comment, flipped = false }) {
    const existing = state.comments.find((c) => c.id === comment.id)
    let delta = 0
    if (existing) {
      if (existing.trashed !== comment.trashed) {
        delta = comment.trashed ? -1 : 1
      }
      commit('UPDATE_COMMENT', {
        id: comment.id,
        values: { ...comment, isUpdating: false, isDeleting: false },
      })
    } else if (flipped) {
      delta = comment.trashed ? -1 : 1
    }
    if (delta !== 0) {
      await updateRowMetadata(this, {
        tableId: comment.table_id,
        rowId: comment.row_id,
        rowMetadataType: COMMENT_COUNT_METADATA,
        updateFunction: incrementCount(delta),
      })
    }
  },
  /**
   * Optimistically changes how the user is notified about a row, and reverts it
   * when the request fails.
   */
  async updateNotificationMode(
    context,
    { tableId, rowId, mode, previousMode = 'mentions', viewId = null }
  ) {
    const apply = (value) =>
      updateRowMetadata(this, {
        tableId,
        rowId,
        rowMetadataType: NOTIFICATION_MODE_METADATA,
        updateFunction: () => value,
      })
    await apply(mode)
    try {
      await RowCommentsService(this.$client).updateNotificationMode({
        tableId,
        rowId,
        mode,
        viewId,
      })
    } catch (error) {
      await apply(previousMode)
      throw error
    }
  },
  async forceUpdateNotificationMode(context, { tableId, rowId, mode }) {
    await updateRowMetadata(this, {
      tableId,
      rowId,
      rowMetadataType: NOTIFICATION_MODE_METADATA,
      updateFunction: () => mode,
    })
  },
}

export const getters = {
  getSortedComments(state) {
    return [...state.comments].sort((a, b) => {
      const byDate = moment.utc(b.created_on).diff(moment.utc(a.created_on))
      return byDate !== 0 ? byDate : b.id - a.id
    })
  },
  getCurrentCount(state) {
    return state.currentCount
  },
  getTotalCount(state) {
    return state.totalCount
  },
  getLoading(state) {
    return state.loading
  },
  getLoaded(state) {
    return state.loaded
  },
}

export default {
  namespaced: true,
  state,
  getters,
  actions,
  mutations,
}
