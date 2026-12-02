import moment from '@baserow/modules/core/moment'
import { clone } from '@baserow/modules/core/utils/object'
import { GroupTaskQueue } from '@baserow/modules/core/utils/queue'
import {
  calculateSingleRowSearchMatches,
  extractRowMetadata,
  getFilters,
  matchSearchFilters,
  reportHiddenRows,
} from '@baserow/modules/database/utils/view'
import RowService from '@baserow/modules/database/services/row'
import ViewService from '@baserow/modules/database/services/view'
import {
  getRowMetadata,
  prepareNewOldAndUpdateRequestValues,
  prepareRowForRequest,
} from '@baserow/modules/database/utils/row'
import { getDefaultSearchModeFromEnv } from '@baserow/modules/database/utils/search'
import fieldOptionsStoreFactory from '@baserow/modules/database/store/view/fieldOptions'
import { CalendarService } from '@baserow/modules/extra_views/services/view'
import {
  DAY_FORMAT,
  getCalendarTimeZone,
  getMonthlyTimestamps,
  getRowDay,
} from '@baserow/modules/extra_views/utils/calendar'

const updateRowQueue = new GroupTaskQueue()
const fieldOptions = fieldOptionsStoreFactory()

export function populateRow(row, metadata = {}) {
  row._ = {
    metadata: getRowMetadata(row, metadata),
    loading: false,
    matchSearch: true,
    fieldSearchMatches: [],
    hiddenByBackend: false,
  }
  return row
}

const compareRows = (dateColumn) => (a, b) => {
  const left = a[dateColumn] || ''
  const right = b[dateColumn] || ''
  if (left !== right) {
    return left < right ? -1 : 1
  }
  const diff = parseFloat(a.order) - parseFloat(b.order)
  return diff !== 0 ? diff : a.id - b.id
}

export const state = () => ({
  ...fieldOptions.state(),
  lastCalendarId: -1,
  dateFieldId: -1,
  dateStacks: {},
  bufferRequestSize: 10,
  selectedDate: moment.utc().startOf('day').toISOString(),
  activeSearchTerm: '',
  hideRowsNotMatchingSearch: true,
  adhocFiltering: false,
  loadingRows: false,
  creating: false,
  // Used to ignore the responses of month requests that arrive out of order.
  lastRequest: 0,
  timeZone: null,
})

export const mutations = {
  ...fieldOptions.mutations,
  RESET(state) {
    state.lastCalendarId = -1
    state.dateFieldId = -1
    state.dateStacks = {}
    state.fieldOptions = {}
    state.timeZone = null
  },
  SET_LAST_CALENDAR_ID(state, id) {
    state.lastCalendarId = id
  },
  SET_DATE_FIELD_ID(state, id) {
    state.dateFieldId = id
  },
  SET_TIME_ZONE(state, timeZone) {
    state.timeZone = timeZone
  },
  SET_SELECTED_DATE(state, date) {
    state.selectedDate = moment.utc(date).toISOString()
  },
  SET_LOADING_ROWS(state, value) {
    state.loadingRows = value
  },
  SET_CREATING(state, value) {
    state.creating = value
  },
  SET_ADHOC_FILTERING(state, value) {
    state.adhocFiltering = value
  },
  SET_SEARCH(state, { activeSearchTerm, hideRowsNotMatchingSearch }) {
    state.activeSearchTerm = activeSearchTerm
    if (hideRowsNotMatchingSearch !== undefined) {
      state.hideRowsNotMatchingSearch = hideRowsNotMatchingSearch
    }
  },
  SET_LAST_REQUEST(state, value) {
    state.lastRequest = value
  },
  SET_DATE_STACKS(state, stacks) {
    state.dateStacks = stacks
  },
  SET_DATE_STACK_LOADING(state, { day, value }) {
    if (state.dateStacks[day]) {
      state.dateStacks[day].loading = value
    }
  },
  ADD_ROWS_TO_DAY(state, { day, rows, count }) {
    const stack = state.dateStacks[day]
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
  INSERT_ROW_IN_DAY(state, { day, index, row }) {
    state.dateStacks[day].results.splice(index, 0, row)
  },
  REMOVE_ROW_FROM_DAY(state, { day, rowId }) {
    const stack = state.dateStacks[day]
    const index = stack.results.findIndex((r) => r.id === rowId)
    if (index > -1) {
      stack.results.splice(index, 1)
    }
  },
  CHANGE_DAY_COUNT(state, { day, delta }) {
    const stack = state.dateStacks[day]
    if (stack) {
      stack.count = Math.max(0, stack.count + delta)
    }
  },
  SET_ROW_VALUE(state, { row, values }) {
    Object.assign(row, values)
  },
  UPDATE_ROW(state, { row, values }) {
    Object.values(state.dateStacks).forEach((stack) => {
      const found = stack.results.find((r) => r.id === row.id)
      if (found) {
        Object.assign(found, values)
      }
    })
  },
  SET_ROW_LOADING(state, { row, value }) {
    if (row._) {
      row._.loading = value
    }
  },
  SET_ROW_HIDDEN_BY_BACKEND(state, row) {
    row._.hiddenByBackend = true
  },
  SET_ROW_SEARCH_MATCHES(state, { row, matchSearch, fieldSearchMatches }) {
    row._.matchSearch = matchSearch
    row._.fieldSearchMatches = fieldSearchMatches
  },
  UPDATE_ROW_METADATA(state, { rowId, rowMetadataType, updateFunction }) {
    Object.values(state.dateStacks).forEach((stack) => {
      const row = stack.results.find((r) => r.id === rowId)
      if (row) {
        row._.metadata[rowMetadataType] = updateFunction(
          row._.metadata[rowMetadataType]
        )
      }
    })
  },
  ADD_FIELD_TO_ALL_ROWS(state, { field, value }) {
    const name = `field_${field.id}`
    Object.values(state.dateStacks).forEach((stack) => {
      stack.results.forEach((row) => {
        if (!(name in row)) {
          row[name] = clone(value)
        }
      })
    })
  },
}

const findRow = (state, rowId) => {
  for (const [day, stack] of Object.entries(state.dateStacks)) {
    const index = stack.results.findIndex((r) => r.id === rowId)
    if (index > -1) {
      return { day, index, row: stack.results[index] }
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
   * Resets the store and loads the month of the selected date.
   */
  async resetAndFetchInitial(
    { commit, dispatch },
    { calendarId, dateFieldId, fields, adhocFiltering }
  ) {
    commit('RESET')
    commit('SET_LAST_CALENDAR_ID', calendarId)
    commit('SET_DATE_FIELD_ID', dateFieldId)
    commit('SET_ADHOC_FILTERING', adhocFiltering)
    commit('SET_SEARCH', { activeSearchTerm: '' })
    return await dispatch('fetchInitial', { calendarId, dateFieldId, fields })
  },
  /**
   * Same as `resetAndFetchInitial`, but keeps the search term and the field options.
   */
  async refreshAndFetchInitial(
    { commit, dispatch },
    {
      calendarId,
      dateFieldId,
      fields,
      adhocFiltering,
      includeFieldOptions = false,
    }
  ) {
    commit('SET_LAST_CALENDAR_ID', calendarId)
    commit('SET_DATE_FIELD_ID', dateFieldId)
    commit('SET_ADHOC_FILTERING', adhocFiltering)
    return await dispatch('fetchInitial', {
      calendarId,
      dateFieldId,
      fields,
      includeFieldOptions,
    })
  },
  /**
   * Fetches the rows of the month of the selected date. When rendering on the server
   * the user timezone is unknown, so the initial fetch is only done if the timezone
   * doesn't depend on the user.
   */
  async fetchInitial(
    { dispatch, getters },
    { calendarId, dateFieldId, fields, includeFieldOptions = true }
  ) {
    const dateField = fields.find((f) => f.id === dateFieldId)
    if (!dateField) {
      return
    }
    if (import.meta.server) {
      const userDependent =
        dateField.date_include_time && !dateField.date_force_timezone
      if (userDependent) {
        return
      }
    }
    return await dispatch('fetchMonthly', {
      dateTime: moment.utc(getters.getSelectedDate),
      fields,
      includeFieldOptions,
    })
  },
  /**
   * Fetches the rows of the whole visible month grid (including the leading and
   * trailing days of the surrounding months).
   */
  async fetchMonthly(
    { commit, getters, rootGetters, dispatch },
    { dateTime, fields, includeFieldOptions = false }
  ) {
    const { $client, $config } = this
    const calendarId = getters.getLastCalendarId
    const dateField = fields.find((f) => f.id === getters.getDateFieldId)
    if (!dateField) {
      return
    }
    const timeZone = getCalendarTimeZone(dateField)
    commit('SET_TIME_ZONE', timeZone)
    commit('SET_SELECTED_DATE', dateTime)
    commit('SET_LOADING_ROWS', true)
    const requestId = getters.getLastRequest + 1
    commit('SET_LAST_REQUEST', requestId)

    const view = rootGetters['view/get'](calendarId)
    const { from, to } = getMonthlyTimestamps(dateTime)
    try {
      const { data } = await CalendarService($client).fetchRows({
        calendarId,
        limit: getters.getBufferRequestSize,
        offset: 0,
        fromTimestamp: from.clone().tz(timeZone, true),
        toTimestamp: to.clone().tz(timeZone, true),
        userTimeZone: timeZone,
        includeFieldOptions,
        search: getters.getServerSearchTerm,
        searchMode: getDefaultSearchModeFromEnv($config),
        publicUrl: rootGetters['page/view/public/getIsPublic'],
        publicAuthToken: rootGetters['page/view/public/getAuthToken'],
        filters: getFilters(view, getters.getAdhocFiltering),
      })
      // Ignore responses of an older request or of another view.
      if (
        requestId !== getters.getLastRequest ||
        calendarId !== getters.getLastCalendarId
      ) {
        return
      }
      const stacks = {}
      Object.keys(data.rows).forEach((day) => {
        stacks[day] = {
          count: data.rows[day].count,
          loading: false,
          results: data.rows[day].results.map((row) =>
            populateRow(row, extractRowMetadata(data, row.id))
          ),
        }
      })
      commit('SET_DATE_STACKS', stacks)
      if (data.field_options) {
        await dispatch('forceUpdateAllFieldOptions', data.field_options)
      }
    } catch (error) {
      if (error?.handler?.code === 'ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD') {
        commit('RESET')
        commit('SET_LAST_CALENDAR_ID', calendarId)
        return
      }
      throw error
    } finally {
      if (requestId === getters.getLastRequest) {
        commit('SET_LOADING_ROWS', false)
      }
    }
  },
  /**
   * Fetches the next rows of one day.
   */
  async fetchMore({ commit, getters, rootGetters }, { date, fields }) {
    const { $client } = this
    const day = moment.utc(date).format(DAY_FORMAT)
    const stack = getters.getDateStack(day)
    if (!stack || stack.loading || stack.results.length >= stack.count) {
      return
    }
    const calendarId = getters.getLastCalendarId
    const view = rootGetters['view/get'](calendarId)
    const timeZone = getters.getTimeZoneOfStore || getCalendarTimeZone(null)
    const start = moment.utc(day, DAY_FORMAT)
    commit('SET_DATE_STACK_LOADING', { day, value: true })
    try {
      const { data } = await CalendarService($client).fetchRows({
        calendarId,
        limit: getters.getBufferRequestSize,
        offset: stack.results.length,
        fromTimestamp: start.clone().tz(timeZone, true),
        toTimestamp: start.clone().tz(timeZone, true),
        userTimeZone: timeZone,
        includeRowMetadata: true,
        search: getters.getServerSearchTerm,
        searchMode: getDefaultSearchModeFromEnv(this.$config),
        publicUrl: rootGetters['page/view/public/getIsPublic'],
        publicAuthToken: rootGetters['page/view/public/getAuthToken'],
        filters: getFilters(view, getters.getAdhocFiltering),
      })
      if (calendarId !== getters.getLastCalendarId) {
        return
      }
      const result = data.rows[day]
      if (result) {
        commit('ADD_ROWS_TO_DAY', {
          day,
          count: result.count,
          rows: result.results.map((row) =>
            populateRow(row, extractRowMetadata(data, row.id))
          ),
        })
      }
    } finally {
      commit('SET_DATE_STACK_LOADING', { day, value: false })
    }
  },
  selectDate({ commit }, date) {
    commit('SET_SELECTED_DATE', date)
  },
  addField({ commit }, { field, value = null }) {
    commit('ADD_FIELD_TO_ALL_ROWS', { field, value })
  },
  updateSearch(
    { commit, dispatch, getters },
    {
      fields,
      activeSearchTerm = getters.getActiveSearchTerm,
      hideRowsNotMatchingSearch = true,
      refreshMatchesOnClient = true,
    }
  ) {
    commit('SET_SEARCH', { activeSearchTerm, hideRowsNotMatchingSearch })
    if (refreshMatchesOnClient) {
      getters.getAllRows.forEach((row) =>
        dispatch('updateSearchMatchesForRow', { row, fields, forced: true })
      )
    }
  },
  updateSearchMatchesForRow(
    { commit, getters },
    { row, fields, overrides, forced = false }
  ) {
    if (getters.getActiveSearchTerm || forced) {
      const matches = calculateSingleRowSearchMatches(
        row,
        getters.getActiveSearchTerm,
        getters.isHidingRowsNotMatchingSearch,
        fields,
        this.$registry,
        getDefaultSearchModeFromEnv(this.$config),
        overrides
      )
      commit('SET_ROW_SEARCH_MATCHES', {
        row,
        matchSearch: matches.matchSearch,
        fieldSearchMatches: matches.fieldSearchMatches,
      })
    }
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
   * Creates a row via the API. The row is added to the store if it matches.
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
        getters.getLastCalendarId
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
   * Called when a row has been created. Adds it to the day of its date value.
   */
  async createdNewRow(
    { state, getters, commit, dispatch },
    { view, fields, values }
  ) {
    if (findRow(state, values.id)) {
      return
    }
    const dateField = fields.find((f) => f.id === getters.getDateFieldId)
    if (!dateField) {
      return
    }
    const row = populateRow(clone(values))
    const matches = await dispatch('rowMatchesFilters', { view, fields, row })
    await dispatch('updateSearchMatchesForRow', { view, fields, row })
    if (!matches || !row._.matchSearch) {
      return
    }
    const day = getRowDay(row, dateField, getters.getTimeZoneOfStore)
    const stack = state.dateStacks[day]
    if (!day || !stack) {
      return
    }
    const compare = compareRows(`field_${dateField.id}`)
    let index = stack.results.findIndex((other) => compare(row, other) < 0)
    if (index === -1) {
      index = stack.results.length
    }
    commit('CHANGE_DAY_COUNT', { day, delta: 1 })
    if (
      index === stack.results.length &&
      stack.results.length < stack.count - 1
    ) {
      return
    }
    commit('INSERT_ROW_IN_DAY', { day, index, row })
  },
  async deleteExistingRow(
    { state, getters, commit, dispatch },
    { table, view, fields, row }
  ) {
    const { $client } = this
    const found = findRow(state, row.id)
    if (found) {
      commit('REMOVE_ROW_FROM_DAY', { day: found.day, rowId: row.id })
      commit('CHANGE_DAY_COUNT', { day: found.day, delta: -1 })
    }
    try {
      await RowService($client).delete(
        table.id,
        row.id,
        getters.getLastCalendarId
      )
    } catch (error) {
      if (found) {
        await dispatch('createdNewRow', { view, fields, values: row })
      }
      throw error
    }
  },
  async deletedExistingRow(
    { state, getters, commit, dispatch },
    { view, fields, row }
  ) {
    const found = findRow(state, row.id)
    if (found) {
      commit('REMOVE_ROW_FROM_DAY', { day: found.day, rowId: row.id })
      commit('CHANGE_DAY_COUNT', { day: found.day, delta: -1 })
      return
    }
    const dateField = fields.find((f) => f.id === getters.getDateFieldId)
    const matches = await dispatch('rowMatchesFilters', { view, fields, row })
    if (dateField && matches) {
      const day = getRowDay(row, dateField, getters.getTimeZoneOfStore)
      commit('CHANGE_DAY_COUNT', { day, delta: -1 })
    }
  },
  /**
   * Called when a row has been updated. Moves the row to the day of its new date
   * value or removes it if it no longer matches the filters or the search.
   */
  async updatedExistingRow(
    { state, getters, commit, dispatch },
    { view, fields, row, values }
  ) {
    const found = findRow(state, row.id)
    const dateField = fields.find((f) => f.id === getters.getDateFieldId)
    if (!found || !dateField) {
      return
    }
    const current = found.row
    const merged = Object.assign(clone(current), values)
    const matches = await dispatch('rowMatchesFilters', {
      view,
      fields,
      row: merged,
    })
    commit('SET_ROW_VALUE', { row: current, values })
    await dispatch('updateSearchMatchesForRow', { view, fields, row: current })
    commit('REMOVE_ROW_FROM_DAY', { day: found.day, rowId: row.id })
    if (!matches || !current._.matchSearch) {
      commit('CHANGE_DAY_COUNT', { day: found.day, delta: -1 })
      return
    }
    const day = getRowDay(merged, dateField, getters.getTimeZoneOfStore)
    const stack = day ? state.dateStacks[day] : null
    if (day !== found.day) {
      commit('CHANGE_DAY_COUNT', { day: found.day, delta: -1 })
      if (stack) {
        commit('CHANGE_DAY_COUNT', { day, delta: 1 })
      }
    }
    if (!stack) {
      return
    }
    const compare = compareRows(`field_${dateField.id}`)
    let index = stack.results.findIndex((other) => compare(current, other) < 0)
    if (index === -1) {
      index = stack.results.length
    }
    if (
      day !== found.day &&
      index === stack.results.length &&
      stack.results.length < stack.count - 1
    ) {
      return
    }
    commit('INSERT_ROW_IN_DAY', { day, index, row: current })
  },
  async updateRowValue(
    { commit, dispatch, getters },
    { table, view, row, field, fields, value, oldValue }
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
          null,
          getters.getLastCalendarId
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
}

export const getters = {
  ...fieldOptions.getters,
  getLastCalendarId(state) {
    return state.lastCalendarId
  },
  getDateFieldId(state) {
    return state.dateFieldId
  },
  getBufferRequestSize(state) {
    return state.bufferRequestSize
  },
  getLastRequest(state) {
    return state.lastRequest
  },
  getSelectedDate(state) {
    return state.selectedDate
  },
  getDateStacks(state) {
    return state.dateStacks
  },
  getDateStack: (state) => (day) => state.dateStacks[day],
  getAllRows(state) {
    return Object.values(state.dateStacks).flatMap((stack) => stack.results)
  },
  getActiveSearchTerm(state) {
    return state.activeSearchTerm
  },
  isHidingRowsNotMatchingSearch(state) {
    return state.hideRowsNotMatchingSearch
  },
  /**
   * The calendar header search always hides the rows not matching, so the search
   * term is always sent to the server.
   */
  getServerSearchTerm(state) {
    return state.hideRowsNotMatchingSearch ? state.activeSearchTerm : ''
  },
  getAdhocFiltering(state) {
    return state.adhocFiltering
  },
  getLoadingRows(state) {
    return state.loadingRows
  },
  getCreating(state) {
    return state.creating
  },
  getTimeZoneOfStore(state) {
    return state.timeZone
  },
  /**
   * The timezone in which the days of the calendar are calculated.
   */
  getTimeZone: (state) => (fields) =>
    getCalendarTimeZone(fields.find((f) => f.id === state.dateFieldId)),
  getDateField: (state) => (fields) =>
    fields.find((f) => f.id === state.dateFieldId),
  getCalendarTimezoneAndDateLoaded(state) {
    return state.timeZone !== null
  },
  getDateFieldIdIfNotTrashed: (state) => (fields) =>
    fields.some((f) => f.id === state.dateFieldId) ? state.dateFieldId : null,
}

export default {
  namespaced: true,
  state,
  getters,
  actions,
  mutations,
}
