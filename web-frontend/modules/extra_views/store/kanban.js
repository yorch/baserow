import { clone } from '@baserow/modules/core/utils/object'
import { GroupTaskQueue } from '@baserow/modules/core/utils/queue'
import {
  getFilters,
  getOrderBy,
  getRowSortFunction,
  matchSearchFilters,
  reportHiddenRows,
  extractRowMetadata,
} from '@baserow/modules/database/utils/view'
import RowService from '@baserow/modules/database/services/row'
import ViewService from '@baserow/modules/database/services/view'
import {
  getRowMetadata,
  prepareNewOldAndUpdateRequestValues,
  prepareRowForRequest,
} from '@baserow/modules/database/utils/row'
import fieldOptionsStoreFactory from '@baserow/modules/database/store/view/fieldOptions'
import { KanbanService } from '@baserow/modules/extra_views/services/view'

export const NULL_STACK_ID = 'null'

const updateRowQueue = new GroupTaskQueue()
const fieldOptions = fieldOptionsStoreFactory()

export function populateRow(row, metadata = {}) {
  row._ = {
    metadata: getRowMetadata(row, metadata),
    loading: false,
    hiddenByBackend: false,
  }
  return row
}

export const stackIdOfValue = (value) =>
  value === null || value === undefined ? NULL_STACK_ID : `${value.id}`

/**
 * Returns the id of the stack the row belongs to, based on the value of the single
 * select field.
 */
export function getStackIdOfRow(row, singleSelectFieldId) {
  return stackIdOfValue(row[`field_${singleSelectFieldId}`])
}

const compareRowsByOrder = (a, b) => {
  const diff = parseFloat(a.order) - parseFloat(b.order)
  return diff !== 0 ? diff : a.id - b.id
}

/**
 * Finds the index where the row must be inserted in the loaded rows of a stack. The
 * view sortings are used if there are any, otherwise the order of the rows.
 */
export function findInsertIndex(results, row, sortFunction = null) {
  const compare = sortFunction || compareRowsByOrder
  let index = results.findIndex((other) => compare(row, other) < 0)
  if (index === -1) {
    index = results.length
  }
  return index
}

export const state = () => ({
  ...fieldOptions.state(),
  lastKanbanId: -1,
  singleSelectFieldId: -1,
  stacks: {},
  bufferRequestSize: 40,
  draggingRow: null,
  draggingOriginalStackId: null,
  draggingOriginalBefore: null,
  adhocFiltering: false,
  adhocSorting: false,
  creating: false,
})

export const mutations = {
  ...fieldOptions.mutations,
  RESET(state) {
    state.lastKanbanId = -1
    state.singleSelectFieldId = -1
    state.stacks = {}
    state.fieldOptions = {}
    state.draggingRow = null
    state.draggingOriginalStackId = null
    state.draggingOriginalBefore = null
  },
  SET_LAST_KANBAN_ID(state, id) {
    state.lastKanbanId = id
  },
  SET_SINGLE_SELECT_FIELD_ID(state, id) {
    state.singleSelectFieldId = id
  },
  SET_BUFFER_REQUEST_SIZE(state, size) {
    state.bufferRequestSize = size
  },
  SET_ADHOC_FILTERING(state, value) {
    state.adhocFiltering = value
  },
  SET_ADHOC_SORTING(state, value) {
    state.adhocSorting = value
  },
  SET_CREATING(state, value) {
    state.creating = value
  },
  SET_STACKS(state, stacks) {
    state.stacks = stacks
  },
  SET_STACK_LOADING(state, { stackId, value }) {
    if (state.stacks[stackId]) {
      state.stacks[stackId].loading = value
    }
  },
  ADD_ROWS_TO_STACK(state, { stackId, rows, count }) {
    const stack = state.stacks[stackId]
    if (!stack) {
      return
    }
    const known = new Set(stack.results.map((r) => r.id))
    rows.forEach((row) => {
      if (!known.has(row.id)) {
        stack.results.push(row)
      }
    })
    stack.count = count
  },
  INSERT_ROW_IN_STACK(state, { stackId, index, row }) {
    state.stacks[stackId].results.splice(index, 0, row)
  },
  REMOVE_ROW_FROM_STACK(state, { stackId, rowId }) {
    const stack = state.stacks[stackId]
    const index = stack.results.findIndex((r) => r.id === rowId)
    if (index > -1) {
      stack.results.splice(index, 1)
    }
  },
  CHANGE_STACK_COUNT(state, { stackId, delta }) {
    const stack = state.stacks[stackId]
    if (stack) {
      stack.count = Math.max(0, stack.count + delta)
    }
  },
  UPDATE_ROW(state, { row, values }) {
    // `row` can be a clone, so the actual row is looked up by id.
    Object.values(state.stacks).forEach((stack) => {
      const found = stack.results.find((r) => r.id === row.id)
      if (found) {
        Object.assign(found, values)
      }
    })
  },
  SET_ROW_VALUE(state, { row, values }) {
    Object.assign(row, values)
  },
  SET_ROW_LOADING(state, { row, value }) {
    if (row._) {
      row._.loading = value
    }
  },
  SET_ROW_HIDDEN_BY_BACKEND(state, row) {
    row._.hiddenByBackend = true
  },
  UPDATE_ROW_METADATA(state, { rowId, rowMetadataType, updateFunction }) {
    Object.values(state.stacks).forEach((stack) => {
      const row = stack.results.find((r) => r.id === rowId)
      if (row) {
        const current = row._.metadata[rowMetadataType]
        row._.metadata[rowMetadataType] = updateFunction(current)
      }
    })
  },
  ADD_FIELD_TO_ALL_ROWS(state, { field, value }) {
    const name = `field_${field.id}`
    Object.values(state.stacks).forEach((stack) => {
      stack.results.forEach((row) => {
        if (!(name in row)) {
          row[name] = clone(value)
        }
      })
    })
  },
  START_ROW_DRAG(state, { row, stackId, before }) {
    state.draggingRow = row
    state.draggingOriginalStackId = stackId
    state.draggingOriginalBefore = before
    row._.dragging = true
  },
  STOP_ROW_DRAG(state) {
    if (state.draggingRow) {
      state.draggingRow._.dragging = false
    }
    state.draggingRow = null
    state.draggingOriginalStackId = null
    state.draggingOriginalBefore = null
  },
}

/**
 * Returns the function that sorts the rows according to the view sortings, or null
 * if the view has none and the order of the rows must be used.
 */
const getSortFunctionFor = (registry, view, fields) =>
  view.sortings && view.sortings.length > 0
    ? getRowSortFunction(registry, view.sortings, fields)
    : null

const findRow = (state, rowId) => {
  for (const [stackId, stack] of Object.entries(state.stacks)) {
    const index = stack.results.findIndex((r) => r.id === rowId)
    if (index > -1) {
      return { stackId, index, row: stack.results[index] }
    }
  }
  return null
}

export const actions = {
  ...fieldOptions.actions,
  reset({ commit }) {
    commit('RESET')
  },
  /**
   * Fetches the first rows of every stack. The responses that arrive after the
   * view has changed are dropped.
   */
  async fetchInitial(
    { commit, getters, rootGetters, dispatch },
    { kanbanId, singleSelectFieldId, adhocFiltering, adhocSorting }
  ) {
    const { $client, $config } = this
    commit('SET_LAST_KANBAN_ID', kanbanId)
    commit('SET_SINGLE_SELECT_FIELD_ID', singleSelectFieldId)
    commit('SET_ADHOC_FILTERING', adhocFiltering)
    commit('SET_ADHOC_SORTING', adhocSorting)

    const view = rootGetters['view/get'](kanbanId)
    const limit = getters.getBufferRequestSize
    const { data } = await KanbanService($client).fetchRows({
      kanbanId,
      limit,
      offset: 0,
      includeFieldOptions: true,
      includeRowMetadata: true,
      publicUrl: rootGetters['page/view/public/getIsPublic'],
      publicAuthToken: rootGetters['page/view/public/getAuthToken'],
      orderBy: getOrderBy(view, adhocSorting),
      filters: getFilters(view, adhocFiltering),
    })
    if (kanbanId !== getters.getLastKanbanId) {
      return
    }
    const stacks = {}
    Object.keys(data.rows).forEach((stackId) => {
      stacks[stackId] = {
        count: data.rows[stackId].count,
        loading: false,
        results: data.rows[stackId].results.map((row) =>
          populateRow(row, extractRowMetadata(data, row.id))
        ),
      }
    })
    // Make sure that the stacks of all the options exist, so they can be rendered.
    if (!stacks[NULL_STACK_ID]) {
      stacks[NULL_STACK_ID] = { count: 0, loading: false, results: [] }
    }
    commit('SET_STACKS', stacks)
    if (data.field_options) {
      await dispatch('forceUpdateAllFieldOptions', data.field_options)
    }
  },
  /**
   * Fetches the next rows of one stack.
   */
  async fetchMore({ commit, getters, rootGetters }, { selectOptionId }) {
    const { $client } = this
    const stackId = `${selectOptionId}`
    const stack = getters.getStack(stackId)
    if (!stack || stack.loading || stack.results.length >= stack.count) {
      return
    }
    const kanbanId = getters.getLastKanbanId
    const view = rootGetters['view/get'](kanbanId)
    commit('SET_STACK_LOADING', { stackId, value: true })
    try {
      const { data } = await KanbanService($client).fetchRows({
        kanbanId,
        limit: getters.getBufferRequestSize,
        offset: stack.results.length,
        includeFieldOptions: false,
        selectOptions: [
          {
            id: stackId === NULL_STACK_ID ? null : parseInt(stackId),
            limit: getters.getBufferRequestSize,
            offset: stack.results.length,
          },
        ],
        publicUrl: rootGetters['page/view/public/getIsPublic'],
        publicAuthToken: rootGetters['page/view/public/getAuthToken'],
        orderBy: getOrderBy(view, getters.getAdhocSorting),
        filters: getFilters(view, getters.getAdhocFiltering),
      })
      if (kanbanId !== getters.getLastKanbanId) {
        return
      }
      const result = data.rows[stackId]
      commit('ADD_ROWS_TO_STACK', {
        stackId,
        count: result.count,
        rows: result.results.map((row) =>
          populateRow(row, extractRowMetadata(data, row.id))
        ),
      })
    } finally {
      commit('SET_STACK_LOADING', { stackId, value: false })
    }
  },
  addField({ commit }, { field, value = null }) {
    commit('ADD_FIELD_TO_ALL_ROWS', { field, value })
  },
  rowMatchesFilters(context, { view, fields, row, overrides = {} }) {
    const values = JSON.parse(JSON.stringify(row))
    Object.assign(values, overrides)
    return view.filters_disabled
      ? true
      : matchSearchFilters(
          this.$registry,
          view.filter_type,
          view.filters,
          view.filter_groups,
          fields,
          values
        )
  },
  /**
   * Creates a new row via the API, in the stack of the select option value that is
   * provided in the values. The row is added to the store if it matches the view.
   */
  async createNewRow(
    { commit, dispatch, getters },
    { view, table, fields, values }
  ) {
    const { $client, $registry, $i18n } = this
    const preparedRow = prepareRowForRequest(values, fields, $registry)
    commit('SET_CREATING', true)
    try {
      const { data } = await RowService($client).batchCreate(
        table.id,
        [preparedRow],
        null,
        null,
        getters.getLastKanbanId
      )
      const [createdRow] = data.items
      const hidden = reportHiddenRows(data, {
        dispatch,
        i18n: $i18n,
        tableId: table.id,
        created: true,
      })
      if (hidden.has(createdRow.id)) {
        return
      }
      return await dispatch('createdNewRow', {
        view,
        fields,
        values: createdRow,
      })
    } finally {
      commit('SET_CREATING', false)
    }
  },
  /**
   * Called when a row has been created (by the user or via the realtime events).
   * The row is inserted into the right stack if it matches the filters.
   */
  async createdNewRow(
    { state, getters, commit, dispatch },
    { view, fields, values }
  ) {
    if (findRow(state, values.id)) {
      return
    }
    const row = populateRow(clone(values))
    const matches = await dispatch('rowMatchesFilters', { view, fields, row })
    if (!matches) {
      return
    }
    const stackId = getStackIdOfRow(row, getters.getSingleSelectFieldId)
    const stack = state.stacks[stackId]
    if (!stack) {
      return
    }
    const sortFunction = getSortFunctionFor(this.$registry, view, fields)
    const index = findInsertIndex(stack.results, row, sortFunction)
    commit('CHANGE_STACK_COUNT', { stackId, delta: 1 })
    // If it would be the last one of a stack that has not been fully loaded, the
    // real position is unknown and the row is loaded when the stack is scrolled.
    if (
      index === stack.results.length &&
      stack.results.length < stack.count - 1
    ) {
      return
    }
    commit('INSERT_ROW_IN_STACK', { stackId, index, row })
  },
  /**
   * Removes a row optimistically and deletes it in the backend.
   */
  async deleteExistingRow(
    { state, getters, commit, dispatch },
    { table, view, fields, row }
  ) {
    const { $client } = this
    const found = findRow(state, row.id)
    if (found) {
      commit('REMOVE_ROW_FROM_STACK', { stackId: found.stackId, rowId: row.id })
      commit('CHANGE_STACK_COUNT', { stackId: found.stackId, delta: -1 })
    }
    try {
      await RowService($client).delete(
        table.id,
        row.id,
        getters.getLastKanbanId
      )
    } catch (error) {
      if (found) {
        await dispatch('createdNewRow', { view, fields, values: row })
      }
      throw error
    }
  },
  /**
   * Called when a row has been deleted (by the user or via realtime events).
   */
  async deletedExistingRow(
    { state, getters, commit, dispatch },
    { view, fields, row }
  ) {
    const found = findRow(state, row.id)
    if (found) {
      commit('REMOVE_ROW_FROM_STACK', { stackId: found.stackId, rowId: row.id })
      commit('CHANGE_STACK_COUNT', { stackId: found.stackId, delta: -1 })
      return
    }
    // The row was not loaded, but it could have been counted.
    const matches = await dispatch('rowMatchesFilters', { view, fields, row })
    if (matches) {
      const stackId = getStackIdOfRow(row, getters.getSingleSelectFieldId)
      commit('CHANGE_STACK_COUNT', { stackId, delta: -1 })
    }
  },
  /**
   * Called when a row has been updated. Moves, inserts or removes the card
   * depending on the filters, the select option and the sortings.
   */
  async updatedExistingRow(
    { state, getters, commit, dispatch },
    { view, fields, row, values }
  ) {
    const found = findRow(state, row.id)
    if (!found) {
      return
    }
    const updatedRow = found.row
    const newValues = { ...values }
    const merged = Object.assign(clone(updatedRow), newValues)
    const matches = await dispatch('rowMatchesFilters', {
      view,
      fields,
      row: merged,
    })
    if (!matches) {
      commit('REMOVE_ROW_FROM_STACK', { stackId: found.stackId, rowId: row.id })
      commit('CHANGE_STACK_COUNT', { stackId: found.stackId, delta: -1 })
      return
    }
    commit('SET_ROW_VALUE', { row: updatedRow, values: newValues })

    const newStackId = getStackIdOfRow(merged, getters.getSingleSelectFieldId)
    const sortFunction = getSortFunctionFor(this.$registry, view, fields)
    // While dragging the position is managed by the drag actions.
    if (updatedRow._.dragging) {
      return
    }
    commit('REMOVE_ROW_FROM_STACK', { stackId: found.stackId, rowId: row.id })
    if (newStackId !== found.stackId) {
      commit('CHANGE_STACK_COUNT', { stackId: found.stackId, delta: -1 })
    }
    const stack = state.stacks[newStackId]
    if (!stack) {
      return
    }
    const index = findInsertIndex(stack.results, updatedRow, sortFunction)
    if (newStackId !== found.stackId) {
      commit('CHANGE_STACK_COUNT', { stackId: newStackId, delta: 1 })
    }
    const notFullyLoaded =
      stack.results.length <
      stack.count - (newStackId !== found.stackId ? 1 : 0)
    if (
      index === stack.results.length &&
      notFullyLoaded &&
      newStackId !== found.stackId
    ) {
      return
    }
    commit('INSERT_ROW_IN_STACK', {
      stackId: newStackId,
      index,
      row: updatedRow,
    })
  },
  /**
   * Updates the value of one field of a row optimistically.
   */
  async updateRowValue(
    { commit, dispatch, getters },
    {
      table,
      view,
      row,
      field,
      fields,
      value,
      oldValue,
      undoRedoActionGroupId = null,
    }
  ) {
    const { $client, $registry, $i18n } = this
    const { newRowValues, oldRowValues, updateRequestValues } =
      prepareNewOldAndUpdateRequestValues(
        row,
        fields,
        field,
        value,
        oldValue,
        $registry
      )
    await dispatch('updatedExistingRow', {
      view,
      fields,
      row,
      values: newRowValues,
    })
    try {
      await updateRowQueue.add(async () => {
        if (row._?.hiddenByBackend) {
          return
        }
        commit('SET_ROW_LOADING', { row, value: true })
        const { data } = await RowService($client).batchUpdate(
          table.id,
          [Object.assign({ id: row.id }, updateRequestValues)],
          undoRedoActionGroupId,
          getters.getLastKanbanId
        )
        const hidden = reportHiddenRows(data, {
          dispatch,
          i18n: $i18n,
          tableId: table.id,
          created: false,
        })
        if (hidden.has(row.id)) {
          commit('SET_ROW_HIDDEN_BY_BACKEND', row)
          await dispatch('deletedExistingRow', { view, fields, row })
        }
      }, row.id)
    } catch (error) {
      await dispatch('updatedExistingRow', {
        view,
        fields,
        row,
        values: oldRowValues,
      })
      throw error
    } finally {
      commit('SET_ROW_LOADING', { row, value: false })
    }
  },
  async refreshRowFromBackend({ commit, rootGetters }, { table, row }) {
    const { $client } = this
    commit('SET_ROW_LOADING', { row, value: true })
    try {
      const { data } = await ViewService($client).fetchRow(
        table.id,
        row.id,
        null,
        rootGetters['page/view/public/getIsPublic'],
        rootGetters['page/view/public/getAuthToken']
      )
      commit('UPDATE_ROW', { row, values: data })
    } finally {
      commit('SET_ROW_LOADING', { row, value: false })
    }
  },
  updateRowMetadata({ commit }, { rowId, rowMetadataType, updateFunction }) {
    commit('UPDATE_ROW_METADATA', { rowId, rowMetadataType, updateFunction })
  },
  /**
   * Starts dragging a card. Remembers the original position so that it can be
   * restored when the request fails.
   */
  startRowDrag({ state, commit }, { row }) {
    const found = findRow(state, row.id)
    if (!found) {
      return
    }
    const before = state.stacks[found.stackId].results[found.index + 1] || null
    commit('START_ROW_DRAG', { row: found.row, stackId: found.stackId, before })
  },
  /**
   * Moves the dragged card to the provided stack, before the provided row (or last
   * if `null`). Only changes the local state.
   */
  forceMoveRowTo({ state, commit }, { row, targetStackId, beforeRow = null }) {
    const found = findRow(state, row.id)
    if (!found || !state.stacks[targetStackId]) {
      return false
    }
    commit('REMOVE_ROW_FROM_STACK', { stackId: found.stackId, rowId: row.id })
    if (found.stackId !== targetStackId) {
      commit('CHANGE_STACK_COUNT', { stackId: found.stackId, delta: -1 })
      commit('CHANGE_STACK_COUNT', { stackId: targetStackId, delta: 1 })
    }
    const results = state.stacks[targetStackId].results
    let index = beforeRow ? results.findIndex((r) => r.id === beforeRow.id) : -1
    if (index === -1) {
      index = results.length
    }
    commit('INSERT_ROW_IN_STACK', {
      stackId: targetStackId,
      index,
      row: found.row,
    })
    return true
  },
  forceMoveRowBefore({ dispatch }, { row, targetRow, targetStackId }) {
    return dispatch('forceMoveRowTo', {
      row,
      targetStackId,
      beforeRow: targetRow,
    })
  },
  /**
   * Stops the drag. If the stack changed, the select option value of the row is
   * updated. If the position changed and the view has no sortings the row is moved
   * in the backend.
   */
  async stopRowDrag(
    { state, commit, dispatch, getters, rootGetters },
    { table, view, fields, undoRedoActionGroupId = null }
  ) {
    const { $client } = this
    const row = state.draggingRow
    if (row === null) {
      return
    }
    const originalStackId = state.draggingOriginalStackId
    const originalBefore = state.draggingOriginalBefore
    const found = findRow(state, row.id)
    commit('STOP_ROW_DRAG')
    if (!found) {
      return
    }
    const results = state.stacks[found.stackId].results
    const before = results[found.index + 1] || null
    const stackChanged = found.stackId !== originalStackId
    const beforeChanged = (before?.id ?? null) !== (originalBefore?.id ?? null)
    const hasSortings = !getters.getAdhocSorting && view.sortings.length > 0

    try {
      if (stackChanged) {
        const field = fields.find(
          (f) => f.id === getters.getSingleSelectFieldId
        )
        const select =
          found.stackId === NULL_STACK_ID
            ? null
            : field.select_options.find((o) => o.id === parseInt(found.stackId))
        const oldValue = clone(row[`field_${field.id}`])
        // The row is already in the new stack, so only the request must be made.
        const { updateRequestValues } = prepareNewOldAndUpdateRequestValues(
          row,
          fields,
          field,
          select,
          oldValue,
          this.$registry
        )
        commit('SET_ROW_VALUE', {
          row,
          values: { [`field_${field.id}`]: select },
        })
        const { data } = await RowService($client).batchUpdate(
          table.id,
          [Object.assign({ id: row.id }, updateRequestValues)],
          undoRedoActionGroupId,
          getters.getLastKanbanId
        )
        const hidden = reportHiddenRows(data, {
          dispatch,
          i18n: this.$i18n,
          tableId: table.id,
          created: false,
        })
        if (hidden.has(row.id)) {
          await dispatch('deletedExistingRow', { view, fields, row })
          return
        }
      }
      if ((stackChanged || beforeChanged) && !hasSortings) {
        await RowService($client).move(
          table.id,
          row.id,
          before !== null ? before.id : null,
          getters.getLastKanbanId,
          undoRedoActionGroupId
        )
      } else if (stackChanged && hasSortings) {
        // The position is determined by the sortings.
        await dispatch('updatedExistingRow', { view, fields, row, values: {} })
      }
    } catch (error) {
      await dispatch('cancelRowDrag', {
        row,
        originalStackId,
        originalBefore,
        view,
        fields,
      })
      throw error
    }
  },
  /**
   * Moves the card back to where it was before the drag started.
   */
  async cancelRowDrag(
    { state, commit, dispatch },
    { row, originalStackId, originalBefore = null, view, fields }
  ) {
    if (state.draggingRow !== null) {
      commit('STOP_ROW_DRAG')
    }
    const found = findRow(state, row.id)
    if (!found) {
      return
    }
    const field = fields.find((f) => f.select_options)
    if (field && found.stackId !== originalStackId) {
      const option =
        originalStackId === NULL_STACK_ID
          ? null
          : field.select_options.find((o) => o.id === parseInt(originalStackId))
      commit('SET_ROW_VALUE', {
        row: found.row,
        values: { [`field_${field.id}`]: option },
      })
    }
    await dispatch('forceMoveRowTo', {
      row,
      targetStackId: originalStackId,
      beforeRow: originalBefore,
    })
  },
  /**
   * Adds a new select option to the single select field, which results in a new
   * stack.
   */
  async createStack(
    { dispatch, getters, rootGetters },
    { fields, color, value }
  ) {
    const field = fields.find((f) => f.id === getters.getSingleSelectFieldId)
    const options = [...field.select_options, { value, color }]
    return await dispatch('updateSelectOptions', { field, options })
  },
  async updateStack({ dispatch, getters }, { fields, id, values }) {
    const field = fields.find((f) => f.id === getters.getSingleSelectFieldId)
    const options = field.select_options.map((o) =>
      o.id === id ? { ...o, ...values } : o
    )
    return await dispatch('updateSelectOptions', { field, options })
  },
  async deleteStack({ dispatch, getters }, { fields, id }) {
    const field = fields.find((f) => f.id === getters.getSingleSelectFieldId)
    const options = field.select_options.filter((o) => o.id !== id)
    return await dispatch('updateSelectOptions', { field, options })
  },
  async updateSelectOptions({ dispatch }, { field, options }) {
    return await dispatch(
      'field/update',
      { field, type: field.type, values: { select_options: options } },
      { root: true }
    )
  },
}

export const getters = {
  ...fieldOptions.getters,
  getLastKanbanId(state) {
    return state.lastKanbanId
  },
  getSingleSelectFieldId(state) {
    return state.singleSelectFieldId
  },
  getBufferRequestSize(state) {
    return state.bufferRequestSize
  },
  getStacks(state) {
    return state.stacks
  },
  getStack: (state) => (stackId) => state.stacks[`${stackId}`],
  getAllRows(state) {
    return Object.values(state.stacks).flatMap((stack) => stack.results)
  },
  getDraggingRow(state) {
    return state.draggingRow
  },
  getAdhocFiltering(state) {
    return state.adhocFiltering
  },
  getAdhocSorting(state) {
    return state.adhocSorting
  },
  getCreating(state) {
    return state.creating
  },
}

export default {
  namespaced: true,
  state,
  getters,
  actions,
  mutations,
}
