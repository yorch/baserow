import moment from '@baserow/modules/core/moment'
import { TestApp } from '@baserow/test/helpers/testApp'
import { WorkspaceAutomationPlugin } from '@baserow/modules/workspace_automation/plugins'
import {
  buildPayload,
  describeSchedule,
  formatTime,
  getAllowedIntervals,
  getDefaultValues,
  getMinimumMinutes,
  parseTime,
  validateValues,
  valuesFromSchedule,
} from '@baserow/modules/workspace_automation/utils/automaticSnapshots'

const t = (key, params = {}) => `${key}${JSON.stringify(params)}`

describe('allowed intervals', () => {
  test('minutes are only offered below an hour', () => {
    expect(getAllowedIntervals(60)).toEqual(['HOUR', 'DAY', 'WEEK', 'MONTH'])
    expect(getAllowedIntervals(5)).toEqual([
      'MINUTE',
      'HOUR',
      'DAY',
      'WEEK',
      'MONTH',
    ])
  })

  test('shorter intervals are hidden for a long minimum', () => {
    expect(getAllowedIntervals(1440)).toEqual(['DAY', 'WEEK', 'MONTH'])
    expect(getAllowedIntervals(10080)).toEqual(['WEEK', 'MONTH'])
    expect(getMinimumMinutes(0)).toBe(1)
    expect(getMinimumMinutes(15)).toBe(15)
  })
})

describe('time helpers', () => {
  test('formats and parses a time', () => {
    expect(formatTime(2, 5)).toBe('02:05')
    expect(parseTime('2:5')).toEqual({ hour: 2, minute: 5 })
    expect(parseTime('24:00')).toBeNull()
    expect(parseTime('nope')).toBeNull()
  })
})

describe('form values', () => {
  test('defaults to a daily schedule at the current time', () => {
    const now = moment.tz('2026-03-01T10:30:00', 'UTC')
    const values = getDefaultValues(60, now)
    expect(values.interval).toBe('DAY')
    expect(values.timezone).toBeTruthy()
  })

  test('falls back to the first interval when days are too short', () => {
    expect(getDefaultValues(10080).interval).toBe('WEEK')
  })

  test('round-trips a daily schedule', () => {
    const values = valuesFromSchedule({
      interval: 'DAY',
      timezone: 'Europe/Paris',
      hour: 3,
      minute: 15,
      day_of_week: 0,
      day_of_month: 1,
    })
    expect(values.time).toBe('03:15')
    expect(buildPayload(values)).toEqual({
      interval: 'DAY',
      timezone: 'Europe/Paris',
      hour: 3,
      minute: 15,
      day_of_week: 0,
      day_of_month: 1,
    })
  })

  test('uses the minute for the minute and hour intervals', () => {
    const minutes = valuesFromSchedule({
      interval: 'MINUTE',
      timezone: 'UTC',
      minute: 10,
      hour: -1,
      day_of_week: -1,
      day_of_month: -1,
    })
    expect(minutes.everyMinutes).toBe(10)
    expect(buildPayload(minutes).minute).toBe(10)
    const hourly = valuesFromSchedule({
      interval: 'HOUR',
      timezone: 'UTC',
      minute: 7,
    })
    expect(buildPayload(hourly).minute).toBe(7)
  })

  test('validates the values', () => {
    const base = getDefaultValues(60)
    expect(validateValues(base, 60)).toEqual({})
    expect(validateValues({ ...base, time: '99:99' }, 60)).toEqual({
      time: true,
    })
    expect(
      validateValues({ ...base, interval: 'MINUTE', everyMinutes: 2 }, 5)
    ).toEqual({ everyMinutes: true })
    expect(
      validateValues({ ...base, interval: 'HOUR', minutePast: 60 }, 60)
    ).toEqual({ minutePast: true })
    expect(validateValues({ ...base, timezone: '' }, 60)).toEqual({
      timezone: true,
    })
  })
})

describe('describeSchedule', () => {
  test('describes every interval', () => {
    expect(describeSchedule(t, { interval: 'MINUTE', minute: 1 })).toContain(
      'automaticSnapshots.everyMinute'
    )
    expect(describeSchedule(t, { interval: 'MINUTE', minute: 5 })).toContain(
      'everyMinutes'
    )
    expect(describeSchedule(t, { interval: 'HOUR', minute: 5 })).toContain(
      'everyHour'
    )
    expect(
      describeSchedule(t, { interval: 'DAY', hour: 1, minute: 0 })
    ).toContain('01:00')
    expect(
      describeSchedule(t, {
        interval: 'WEEK',
        day_of_week: 2,
        hour: 1,
        minute: 0,
      })
    ).toContain('automaticSnapshots.wednesday')
  })

  test('mentions shorter months after day 28', () => {
    const month = { interval: 'MONTH', day_of_month: 31, hour: 1, minute: 0 }
    expect(describeSchedule(t, month)).toContain('shorterMonths')
    expect(describeSchedule(t, { ...month, day_of_month: 5 })).not.toContain(
      'shorterMonths'
    )
  })
})

describe('registration', () => {
  let testApp
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  test('registers the plugin and the failure notification', () => {
    const registry = testApp.getRegistry()
    expect(registry.exists('plugin', 'workspace_automation')).toBe(true)
    expect(registry.exists('notification', 'automatic_snapshot_failed')).toBe(
      true
    )
  })

  test('the plugin adds the modal section and the settings', () => {
    const plugin = new WorkspaceAutomationPlugin({ app: {} })
    expect(plugin.getSnapshotModalComponents({}, {})).toHaveLength(1)
    expect(plugin.getWorkspaceSnapshotSettingsComponents({})).toHaveLength(1)
  })
})
