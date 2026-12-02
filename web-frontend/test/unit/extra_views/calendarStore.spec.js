import moment from '@baserow/modules/core/moment'
import { TestApp } from '@baserow/test/helpers/testApp'

const STORE = 'page/view/calendar'

const dateOnlyField = {
  id: 2,
  name: 'Date',
  type: 'date',
  date_include_time: false,
  date_force_timezone: null,
}
const dateTimeField = {
  ...dateOnlyField,
  date_include_time: true,
  date_force_timezone: 'Europe/Paris',
}
const textField = { id: 1, name: 'Name', type: 'text', primary: true }

const row = (id, date) => ({
  id,
  order: `${id}.00000000000000000000`,
  field_1: `Row ${id}`,
  field_2: date,
})

const view = {
  id: 1,
  type: 'calendar',
  table_id: 1,
  name: 'Calendar',
  order: 1,
  filter_type: 'AND',
  filters: [],
  filter_groups: [],
  filters_disabled: false,
  sortings: [],
  group_bys: [],
  decorations: [],
  public: false,
  ical_public: false,
  date_field: 2,
}

describe('calendar store', () => {
  let testApp = null
  let store = null

  const load = async (dateField) => {
    const fields = [textField, dateField]
    testApp.mock.onGet('/database/views/calendar/1/').reply(200, {
      rows: {
        '2024-03-05': { count: 2, results: [row(1, '2024-03-05')] },
        '2024-03-06': { count: 0, results: [] },
      },
    })
    await store.dispatch(`${STORE}/resetAndFetchInitial`, {
      calendarId: 1,
      dateFieldId: 2,
      fields,
      adhocFiltering: false,
    })
    return fields
  }

  beforeEach(async () => {
    testApp = new TestApp()
    store = testApp.getStore()
    await store.dispatch('view/forceCreate', { data: { ...view } })
  })

  afterEach(() => {
    testApp.afterEach()
  })

  const stack = (day) => store.getters[`${STORE}/getDateStack`](day)
  const selected = () => store.getters['view/get'](1)

  test('fetching stores the stacks per day and the time zone', async () => {
    await load(dateOnlyField)
    expect(stack('2024-03-05').count).toBe(2)
    expect(stack('2024-03-05').results.map((r) => r.id)).toEqual([1])
    expect(store.getters[`${STORE}/getTimeZoneOfStore`]).toBe('UTC')
    expect(store.getters[`${STORE}/getDateFieldId`]).toBe(2)
  })

  test('a forced time zone of the field is used for the days', async () => {
    await load(dateTimeField)
    expect(store.getters[`${STORE}/getTimeZoneOfStore`]).toBe('Europe/Paris')
  })

  test('the requested range stays below the maximum of the backend', async () => {
    await load(dateOnlyField)
    const request = testApp.mock.history.get.find((r) =>
      r.url.includes('/database/views/calendar/1/')
    )
    const params = request.params
    const from = moment.utc(params.get('from_timestamp'))
    const to = moment.utc(params.get('to_timestamp'))
    expect(to.diff(from, 'days')).toBeLessThanOrEqual(45)
  })

  test('createdNewRow adds the row to the day of its date', async () => {
    const fields = await load(dateOnlyField)
    await store.dispatch(`${STORE}/createdNewRow`, {
      view: selected(),
      fields,
      values: row(7, '2024-03-06'),
    })
    expect(stack('2024-03-06').results.map((r) => r.id)).toEqual([7])
    expect(stack('2024-03-06').count).toBe(1)
  })

  test('updatedExistingRow moves the row to another day', async () => {
    const fields = await load(dateOnlyField)
    await store.dispatch(`${STORE}/updatedExistingRow`, {
      view: selected(),
      fields,
      row: { id: 1 },
      values: { field_2: '2024-03-06' },
    })
    expect(stack('2024-03-05').results).toEqual([])
    expect(stack('2024-03-06').results.map((r) => r.id)).toEqual([1])
    expect(stack('2024-03-05').count).toBe(1)
    expect(stack('2024-03-06').count).toBe(1)
  })

  test('deletedExistingRow removes the row and decreases the count', async () => {
    const fields = await load(dateOnlyField)
    await store.dispatch(`${STORE}/deletedExistingRow`, {
      view: selected(),
      fields,
      row: row(1, '2024-03-05'),
    })
    expect(stack('2024-03-05').results).toEqual([])
    expect(stack('2024-03-05').count).toBe(1)
  })

  test('reset clears the stacks', async () => {
    await load(dateOnlyField)
    await store.dispatch(`${STORE}/reset`)
    expect(stack('2024-03-05')).toBeUndefined()
  })
})
