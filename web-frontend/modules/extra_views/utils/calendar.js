import moment from '@baserow/modules/core/moment'

export const DAY_FORMAT = 'YYYY-MM-DD'
export const CALENDAR_WEEKS = 6

/**
 * Returns the first day of the week of the current locale as a number (0 = Sunday).
 */
export function getFirstDayOfWeek() {
  return moment.localeData().firstDayOfWeek()
}

/**
 * Returns the moment objects of every day displayed in the month grid of the
 * provided date, including the leading and trailing days of the surrounding months.
 * The grid always contains six weeks.
 */
export function getMonthGridDays(date, firstDayOfWeek = getFirstDayOfWeek()) {
  const startOfMonth = moment.utc(date).startOf('month')
  const offset = (startOfMonth.day() - firstDayOfWeek + 7) % 7
  const first = startOfMonth.clone().subtract(offset, 'days')
  return Array.from({ length: CALENDAR_WEEKS * 7 }, (_, index) =>
    first.clone().add(index, 'days')
  )
}

/**
 * Returns the `from` and `to` timestamps (ISO strings) of the visible month grid.
 * The `to` timestamp is the start of the last displayed day, so it must always stay
 * below the maximum range of 45 days of the backend.
 */
export function getMonthlyTimestamps(date, firstDayOfWeek) {
  const days = getMonthGridDays(date, firstDayOfWeek)
  return {
    from: days[0].clone().startOf('day'),
    to: days[days.length - 1].clone().endOf('day'),
  }
}

/**
 * Returns the timezone in which the days of the calendar must be calculated.
 */
export function getCalendarTimeZone(dateField, fallback = null) {
  if (!dateField) {
    return fallback || moment.tz.guess()
  }
  if (!dateField.date_include_time) {
    return 'UTC'
  }
  return dateField.date_force_timezone || fallback || moment.tz.guess()
}

/**
 * Returns the `YYYY-MM-DD` day string of the date value of a row in the provided
 * timezone. Returns `null` if the row doesn't have a date.
 */
export function getRowDay(row, dateField, timeZone) {
  const value = row[`field_${dateField.id}`]
  if (!value) {
    return null
  }
  if (!dateField.date_include_time) {
    return `${value}`.substring(0, 10)
  }
  return moment.tz(value, timeZone).format(DAY_FORMAT)
}
