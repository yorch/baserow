import {
  DAY_FORMAT,
  getCalendarTimeZone,
  getMonthGridDays,
  getMonthlyTimestamps,
  getRowDay,
} from '@baserow/modules/extra_views/utils/calendar'

describe('calendar utils', () => {
  test('the month grid always has six full weeks starting on the first weekday', () => {
    // March 2024 starts on a Friday.
    const monday = getMonthGridDays('2024-03-15T00:00:00Z', 1)
    expect(monday).toHaveLength(42)
    expect(monday[0].format(DAY_FORMAT)).toBe('2024-02-26')
    expect(monday[41].format(DAY_FORMAT)).toBe('2024-04-07')
    const sunday = getMonthGridDays('2024-03-15T00:00:00Z', 0)
    expect(sunday[0].format(DAY_FORMAT)).toBe('2024-02-25')
    expect(sunday[0].day()).toBe(0)
  })

  test('the monthly range fits in the maximum range of the backend', () => {
    const { from, to } = getMonthlyTimestamps('2024-03-15T00:00:00Z', 1)
    expect(from.format(DAY_FORMAT)).toBe('2024-02-26')
    expect(to.format(DAY_FORMAT)).toBe('2024-04-07')
    expect(to.diff(from, 'days')).toBeLessThanOrEqual(45)
  })

  test('timezone of the calendar', () => {
    expect(
      getCalendarTimeZone({ date_include_time: false }, 'Asia/Tokyo')
    ).toBe('UTC')
    expect(
      getCalendarTimeZone(
        { date_include_time: true, date_force_timezone: 'Europe/Paris' },
        'Asia/Tokyo'
      )
    ).toBe('Europe/Paris')
    expect(getCalendarTimeZone({ date_include_time: true }, 'Asia/Tokyo')).toBe(
      'Asia/Tokyo'
    )
  })

  test('day of a row', () => {
    const dateOnly = { id: 1, date_include_time: false }
    const withTime = { id: 2, date_include_time: true }
    expect(getRowDay({ field_1: '2024-03-05' }, dateOnly, 'UTC')).toBe(
      '2024-03-05'
    )
    expect(getRowDay({ field_1: null }, dateOnly, 'UTC')).toBeNull()
    const row = { field_2: '2024-03-05T23:30:00Z' }
    expect(getRowDay(row, withTime, 'UTC')).toBe('2024-03-05')
    expect(getRowDay(row, withTime, 'Europe/Paris')).toBe('2024-03-06')
    expect(getRowDay(row, withTime, 'America/New_York')).toBe('2024-03-05')
  })
})
