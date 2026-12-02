import moment from '@baserow/modules/core/moment'

export const INTERVALS = ['MINUTE', 'HOUR', 'DAY', 'WEEK', 'MONTH']

// The shortest time between two runs. A month is counted as 28 days, like the backend.
export const INTERVAL_MINUTES = {
  HOUR: 60,
  DAY: 1440,
  WEEK: 10080,
  MONTH: 40320,
}

export const WEEKDAYS = [
  'monday',
  'tuesday',
  'wednesday',
  'thursday',
  'friday',
  'saturday',
  'sunday',
]

export const OPERATIONS = {
  readWorkspace: 'workspace.read_automatic_snapshot_schedule',
  updateWorkspace: 'workspace.update_automatic_snapshot_schedule',
  readApplication: 'application.read_automatic_snapshot_schedule',
  updateApplication: 'application.update_automatic_snapshot_schedule',
}

/**
 * The intervals that can be chosen. "Every N minutes" only exists when the minimum
 * time between two runs is shorter than an hour.
 */
export function listPermittedIntervals(minIntervalMinutes) {
  return INTERVALS.filter((interval) => {
    if (interval === 'MINUTE') {
      return minIntervalMinutes < 60
    }
    return INTERVAL_MINUTES[interval] >= minIntervalMinutes
  })
}

/** The shortest number of minutes a user can pick for the MINUTE interval. */
export function getMinimumMinutes(minIntervalMinutes) {
  return Math.max(1, minIntervalMinutes)
}

const pad = (value) => String(value).padStart(2, '0')

export function formatTime(hour, minute) {
  return `${pad(hour)}:${pad(minute)}`
}

/**
 * Parses a time like `02:00` or `2:5`.
 * @returns {{hour: number, minute: number}|null}
 */
export function parseTime(value) {
  const match = /^\s*(\d{1,2}):(\d{1,2})\s*$/.exec(value || '')
  if (!match) {
    return null
  }
  const hour = parseInt(match[1], 10)
  const minute = parseInt(match[2], 10)
  if (hour > 23 || minute > 59) {
    return null
  }
  return { hour, minute }
}

/**
 * The values of the form of a new schedule: every day at the current time in the
 * timezone of the user, so the runs of different workspaces are spread over the day.
 */
export function getDefaultValues(minIntervalMinutes = 60, now = moment()) {
  const timezone = moment.tz.guess() || 'UTC'
  const local = now.clone().tz(timezone)
  return {
    interval: listPermittedIntervals(minIntervalMinutes).includes('DAY')
      ? 'DAY'
      : listPermittedIntervals(minIntervalMinutes)[0],
    timezone,
    time: formatTime(local.hour(), local.minute()),
    everyMinutes: getMinimumMinutes(minIntervalMinutes),
    minutePast: 0,
    dayOfWeek: 0,
    dayOfMonth: 1,
  }
}

/** Converts a schedule returned by the API to the values of the form. */
export function valuesFromSchedule(schedule, minIntervalMinutes = 60) {
  const defaults = getDefaultValues(minIntervalMinutes)
  const values = {
    ...defaults,
    interval: schedule.interval,
    timezone: schedule.timezone,
    dayOfWeek: schedule.day_of_week,
    dayOfMonth: schedule.day_of_month,
  }
  if (schedule.interval === 'MINUTE') {
    values.everyMinutes = schedule.minute
  } else if (schedule.interval === 'HOUR') {
    values.minutePast = schedule.minute
  } else {
    values.time = formatTime(schedule.hour, schedule.minute)
  }
  return values
}

/**
 * Validates the form values.
 * @returns {object} an object with the name of every invalid value set to `true`.
 */
export function validateValues(values, minIntervalMinutes = 60) {
  const errors = {}
  if (values.interval === 'MINUTE') {
    const minutes = Number(values.everyMinutes)
    if (
      !Number.isInteger(minutes) ||
      minutes < getMinimumMinutes(minIntervalMinutes) ||
      minutes > 59
    ) {
      errors.everyMinutes = true
    }
  } else if (values.interval === 'HOUR') {
    const minute = Number(values.minutePast)
    if (!Number.isInteger(minute) || minute < 0 || minute > 59) {
      errors.minutePast = true
    }
  } else if (parseTime(values.time) === null) {
    errors.time = true
  }
  if (!values.timezone) {
    errors.timezone = true
  }
  return errors
}

/** Converts the values of the form to the body of the API. */
export function buildPayload(values) {
  const payload = {
    interval: values.interval,
    timezone: values.timezone,
    day_of_week: values.dayOfWeek,
    day_of_month: values.dayOfMonth,
  }
  if (values.interval === 'MINUTE') {
    payload.minute = Number(values.everyMinutes)
  } else if (values.interval === 'HOUR') {
    payload.minute = Number(values.minutePast)
  } else {
    const { hour, minute } = parseTime(values.time)
    payload.hour = hour
    payload.minute = minute
  }
  return payload
}

/**
 * A human readable summary of a schedule.
 * @param t the translate function.
 */
export function formatSchedule(t, schedule) {
  const time = formatTime(schedule.hour, schedule.minute)
  switch (schedule.interval) {
    case 'MINUTE':
      return schedule.minute === 1
        ? t('automaticSnapshots.everyMinute')
        : t('automaticSnapshots.everyMinutes', { minutes: schedule.minute })
    case 'HOUR':
      return t('automaticSnapshots.everyHour', { minute: schedule.minute })
    case 'DAY':
      return t('automaticSnapshots.everyDay', { time })
    case 'WEEK':
      return t('automaticSnapshots.everyWeek', {
        day: t(`automaticSnapshots.${WEEKDAYS[schedule.day_of_week]}`),
        time,
      })
    default:
      return `${t('automaticSnapshots.everyMonth', {
        day: schedule.day_of_month,
        time,
      })}${
        schedule.day_of_month > 28
          ? ` ${t('automaticSnapshots.shorterMonths')}`
          : ''
      }`
  }
}
