import addPublicAuthTokenHeader from '@baserow/modules/database/utils/publicView'
import bufferedRowService from '@baserow/modules/database/services/view/bufferedRows'
import { LINKED_ITEMS_LOAD_ALL } from '@baserow/modules/database/constants'

const appendFilters = (params, filters) => {
  Object.keys(filters).forEach((key) => {
    filters[key].forEach((value) => {
      params.append(key, value)
    })
  })
}

const appendLinkedItems = (params, limitLinkedItems) => {
  if (limitLinkedItems !== LINKED_ITEMS_LOAD_ALL && limitLinkedItems !== null) {
    params.append('limit_linked_items', limitLinkedItems)
  }
}

const buildIncludes = (includeFieldOptions, includeRowMetadata) => {
  const include = []
  if (includeFieldOptions) {
    include.push('field_options')
  }
  if (includeRowMetadata) {
    include.push('row_metadata')
  }
  return include
}

export function KanbanService(client) {
  return {
    /**
     * Fetches the rows of the kanban view grouped per select option. The optional
     * `selectOptions` is a list of `{id, limit, offset}` where `id` can be `null`
     * for the stack without a value. When provided only these stacks are returned.
     */
    fetchRows({
      kanbanId,
      limit = 100,
      offset = null,
      signal = null,
      includeFieldOptions = false,
      includeRowMetadata = true,
      selectOptions = [],
      publicUrl = false,
      publicAuthToken = null,
      orderBy = null,
      filters = {},
      limitLinkedItems = null,
    }) {
      const params = new URLSearchParams()
      params.append('limit', limit)
      if (offset !== null) {
        params.append('offset', offset)
      }
      const include = buildIncludes(includeFieldOptions, includeRowMetadata)
      if (include.length > 0) {
        params.append('include', include.join(','))
      }
      selectOptions.forEach(({ id, limit: l, offset: o }) => {
        let value = `${id === null || id === undefined ? 'null' : id}`
        if (l !== undefined && l !== null) {
          value += `,${l}`
          if (o !== undefined && o !== null) {
            value += `,${o}`
          }
        }
        params.append('select_option', value)
      })
      if (orderBy || orderBy === '') {
        params.append('order_by', orderBy)
      }
      appendLinkedItems(params, limitLinkedItems)
      appendFilters(params, filters)

      const config = { params }
      if (publicAuthToken) {
        addPublicAuthTokenHeader(config, publicAuthToken)
      }
      if (signal !== null) {
        config.signal = signal
      }
      const url = publicUrl ? 'public/rows/' : ''
      return client.get(`/database/views/kanban/${kanbanId}/${url}`, config)
    },
  }
}

export function CalendarService(client) {
  return {
    /**
     * Fetches the rows grouped per day between the provided timestamps.
     */
    fetchRows({
      calendarId,
      limit = 100,
      offset = null,
      includeFieldOptions = false,
      includeRowMetadata = true,
      fromTimestamp,
      toTimestamp,
      userTimeZone = null,
      publicUrl = false,
      publicAuthToken = null,
      search = '',
      searchMode = '',
      filters = {},
      limitLinkedItems = null,
      signal = null,
    }) {
      const params = new URLSearchParams()
      params.append('limit', limit)
      if (offset !== null) {
        params.append('offset', offset)
      }
      params.append('from_timestamp', toIso(fromTimestamp))
      params.append('to_timestamp', toIso(toTimestamp))
      if (userTimeZone) {
        params.append('user_timezone', userTimeZone)
      }
      const include = buildIncludes(includeFieldOptions, includeRowMetadata)
      if (include.length > 0) {
        params.append('include', include.join(','))
      }
      if (search) {
        params.append('search', search)
        if (searchMode) {
          params.append('search_mode', searchMode)
        }
      }
      appendLinkedItems(params, limitLinkedItems)
      appendFilters(params, filters)

      const config = { params }
      if (publicAuthToken) {
        addPublicAuthTokenHeader(config, publicAuthToken)
      }
      if (signal !== null) {
        config.signal = signal
      }
      const url = publicUrl ? 'public/rows/' : ''
      return client.get(`/database/views/calendar/${calendarId}/${url}`, config)
    },
    rotateSlug(viewId) {
      return client.post(`/database/views/calendar/${viewId}/ical_slug_rotate/`)
    },
  }
}

function toIso(value) {
  if (value && typeof value.toISOString === 'function') {
    return value.toISOString()
  }
  if (value && typeof value.toDate === 'function') {
    return value.toDate().toISOString()
  }
  return value
}

export const TimelineService = (client) =>
  bufferedRowService(client, 'timeline')
