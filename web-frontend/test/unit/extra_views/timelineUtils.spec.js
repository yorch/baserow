import moment from '@baserow/modules/core/moment'
import { TestApp } from '@baserow/test/helpers/testApp'
import {
  dateFieldsAreCompatible,
  dateSettinsAreValid,
  filterDateFields,
  getBarGeometry,
  getDateField,
  getRowDateValue,
  getTimelineRange,
  MIN_BAR_WIDTH,
  pixelsToSteps,
  shiftDateValue,
  shiftTimelineDate,
} from '@baserow/modules/extra_views/utils/timeline'

const dateField = (id, props = {}) => ({
  id,
  type: 'date',
  date_include_time: false,
  date_force_timezone: null,
  ...props,
})

describe('timeline date field compatibility', () => {
  // Mirrors the cases of the backend `date_fields_are_compatible` tests.
  const cases = [
    [{}, {}, true],
    [{ date_include_time: true }, { date_include_time: true }, true],
    [{ date_include_time: true }, {}, false],
    [{}, { date_include_time: true }, false],
    [
      { date_include_time: true, date_force_timezone: 'Europe/Paris' },
      { date_include_time: true, date_force_timezone: 'Europe/Paris' },
      true,
    ],
    [
      { date_include_time: true, date_force_timezone: 'Europe/Paris' },
      { date_include_time: true, date_force_timezone: 'UTC' },
      false,
    ],
    [
      { date_include_time: true, date_force_timezone: 'UTC' },
      { date_include_time: true },
      false,
    ],
    // The timezone is irrelevant when the time isn't included.
    [
      { date_force_timezone: 'UTC' },
      { date_force_timezone: 'Europe/Paris' },
      true,
    ],
  ]

  test.each(cases)('%j and %j -> %s', (a, b, expected) => {
    expect(dateFieldsAreCompatible(dateField(1, a), dateField(2, b))).toBe(
      expected
    )
  })

  test('missing fields are never compatible nor valid', () => {
    expect(dateFieldsAreCompatible(null, dateField(1))).toBe(false)
    expect(dateSettinsAreValid(dateField(1), null)).toBe(false)
    expect(dateSettinsAreValid(dateField(1), dateField(2))).toBe(true)
  })
})

describe('timeline field helpers', () => {
  let testApp = null
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  test('filterDateFields and getDateField only keep date capable fields', () => {
    const registry = testApp.getRegistry()
    const fields = [
      dateField(1),
      { id: 2, type: 'text' },
      { id: 3, type: 'created_on' },
    ]
    expect(filterDateFields(registry, fields).map((f) => f.id)).toEqual([1, 3])
    expect(getDateField(registry, fields, 2)).toBeNull()
    expect(getDateField(registry, fields, 1)).toBe(fields[0])
    expect(getDateField(registry, fields, null)).toBeNull()
    expect(getDateField(registry, fields, 99)).toBeNull()
  })

  test('getRowDateValue', () => {
    const field = dateField(7)
    expect(getRowDateValue(null, { field_7: '2024-01-01' }, field)).toBe(
      '2024-01-01'
    )
    expect(getRowDateValue(null, { field_7: '' }, field)).toBeNull()
    expect(getRowDateValue(null, {}, field)).toBeNull()
    expect(getRowDateValue(null, {}, null)).toBeNull()
  })
})

describe('timeline geometry', () => {
  const range = getTimelineRange('2024-03-15T10:00:00Z', 'month')

  test('range of the timescales', () => {
    expect(range.start.toISOString()).toBe('2024-03-01T00:00:00.000Z')
    expect(range.end.toISOString()).toBe('2024-04-01T00:00:00.000Z')
    const week = getTimelineRange('2024-03-15T10:00:00Z', 'week')
    expect(week.end.diff(week.start, 'days')).toBe(7)
    const year = getTimelineRange('2024-03-15T10:00:00Z', 'year')
    expect(year.start.toISOString()).toBe('2024-01-01T00:00:00.000Z')
    expect(getTimelineRange('2024-03-15', 'unknown').end.month()).toBe(3)
  })

  test('shiftTimelineDate', () => {
    expect(shiftTimelineDate('2024-03-15T00:00:00.000Z', 'month', 1)).toBe(
      '2024-04-15T00:00:00.000Z'
    )
    expect(shiftTimelineDate('2024-03-15T00:00:00.000Z', 'week', -1)).toBe(
      '2024-03-08T00:00:00.000Z'
    )
  })

  test('date only bars include the end day', () => {
    // 31 days in the range, 310px wide => 10px per day.
    const geometry = getBarGeometry(
      '2024-03-02',
      '2024-03-03',
      range,
      310,
      false
    )
    expect(geometry.left).toBeCloseTo(10)
    expect(geometry.width).toBeCloseTo(20)
    expect(geometry.startsBefore).toBe(false)
    expect(geometry.endsAfter).toBe(false)
  })

  test('datetime bars use the exact instants', () => {
    const geometry = getBarGeometry(
      '2024-03-01T00:00:00Z',
      '2024-03-01T12:00:00Z',
      range,
      310,
      true
    )
    expect(geometry.left).toBe(0)
    // 12 hours of 31 days over 310px is 5px, below the minimum bar width.
    expect(geometry.width).toBe(MIN_BAR_WIDTH)
  })

  test('bars are clipped, swapped and hidden outside the range', () => {
    const clipped = getBarGeometry(
      '2024-02-20',
      '2024-03-02',
      range,
      310,
      false
    )
    expect(clipped.left).toBe(0)
    expect(clipped.startsBefore).toBe(true)
    expect(clipped.width).toBeCloseTo(20)
    const swapped = getBarGeometry(
      '2024-03-03',
      '2024-03-02',
      range,
      310,
      false
    )
    expect(swapped.left).toBeCloseTo(10)
    expect(getBarGeometry('2024-05-01', '2024-05-02', range, 310, false)).toBe(
      null
    )
    expect(getBarGeometry(null, '2024-03-02', range, 310, false)).toBeNull()
    expect(getBarGeometry('nope', 'nope', range, 310, false)).toBeNull()
  })

  test('drag offset math', () => {
    expect(pixelsToSteps(25, range, 310, 'day')).toBe(3)
    expect(pixelsToSteps(-14, range, 310, 'day')).toBe(-1)
    expect(pixelsToSteps(2, range, 310, 'day')).toBe(0)
    expect(shiftDateValue('2024-03-02', 3, 'day', false)).toBe('2024-03-05')
    expect(shiftDateValue('2024-03-02T10:00:00Z', -2, 'hour', true)).toBe(
      moment.utc('2024-03-02T08:00:00Z').toISOString()
    )
  })
})
