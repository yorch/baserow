import moment from '@baserow/modules/core/moment'

/**
 * Utilities of the timeline view. The compatibility rules must mirror the backend
 * rules in `baserow.contrib.extra_views.utils.date_fields_are_compatible`.
 */

export const TIMESCALES = ['day', 'week', 'month', 'year']

/**
 * Settings per timescale: the number of visible columns (in units of `unit`), the
 * unit of one column and the step in which bars are moved.
 */
export const TIMESCALE_SETTINGS = {
  day: { columns: 24, unit: 'hour', step: 'hour', format: 'HH' },
  week: { columns: 7, unit: 'day', step: 'day', format: 'dd D' },
  month: { columns: 31, unit: 'day', step: 'day', format: 'D' },
  year: { columns: 12, unit: 'month', step: 'day', format: 'MMM' },
}

/**
 * Returns the fields that can be used as date field in the timeline.
 */
export function filterDateFields(registry, fields) {
  return fields.filter((field) => {
    const type = registry.get('field', field.type)
    return !!type.canRepresentDate(field)
  })
}

/**
 * Returns the field with the provided id if it can represent a date.
 */
export function getDateField(registry, fields, fieldId) {
  if (fieldId === null || fieldId === undefined) {
    return null
  }
  const field = fields.find((f) => f.id === fieldId)
  if (!field) {
    return null
  }
  const type = registry.get('field', field.type)
  return type.canRepresentDate(field) ? field : null
}

/**
 * Two date fields are compatible when they both include the time or both don't and,
 * when the time is included, use the same forced timezone.
 */
export function dateFieldsAreCompatible(start, end) {
  if (!start || !end) {
    return false
  }
  const startTime = !!start.date_include_time
  const endTime = !!end.date_include_time
  if (startTime !== endTime) {
    return false
  }
  if (startTime) {
    return (
      (start.date_force_timezone || null) === (end.date_force_timezone || null)
    )
  }
  return true
}

/**
 * Whether both fields exist and can be used together.
 */
export function dateSettinsAreValid(start, end) {
  return !!start && !!end && dateFieldsAreCompatible(start, end)
}

/**
 * Returns the raw date value of the row for the provided date field, or null.
 */
export function getRowDateValue(registry, row, field) {
  if (!field) {
    return null
  }
  const value = row[`field_${field.id}`]
  return value === undefined || value === '' ? null : value
}

export const MIN_BAR_WIDTH = 6

/**
 * Returns the visible `{ start, end }` moment range (UTC, `end` exclusive) of the
 * provided timescale around the provided date.
 */
export function getTimelineRange(date, timescale) {
  const unit = TIMESCALES.includes(timescale) ? timescale : 'month'
  const start = moment.utc(date).startOf(unit)
  return { start, end: start.clone().add(1, unit) }
}

/**
 * Returns the previous or next date for the timescale, `direction` is -1 or 1.
 */
export function shiftTimelineDate(date, timescale, direction) {
  return moment.utc(date).add(direction, timescale).toISOString()
}

/**
 * Calculates the horizontal position of a bar in pixels. The values are the raw
 * values of the start and end date field of the row. When the dates don't include
 * the time, the end day is part of the bar. Returns `null` if the bar is outside
 * of the range or if the row doesn't have valid dates.
 */
export function getBarGeometry(
  startValue,
  endValue,
  range,
  width,
  includeTime
) {
  if (!startValue || !endValue) {
    return null
  }
  let start = moment.utc(startValue)
  let end = moment.utc(endValue)
  if (!start.isValid() || !end.isValid()) {
    return null
  }
  if (end.isBefore(start)) {
    ;[start, end] = [end, start]
  }
  if (!includeTime) {
    start = start.startOf('day')
    end = end.startOf('day').add(1, 'day')
  }
  if (!end.isAfter(range.start) || !start.isBefore(range.end)) {
    return null
  }
  const total = range.end.diff(range.start)
  const left = (Math.max(start.diff(range.start), 0) / total) * width
  const right = (Math.min(end.diff(range.start), total) / total) * width
  return {
    left,
    width: Math.max(right - left, MIN_BAR_WIDTH),
    startsBefore: start.isBefore(range.start),
    endsAfter: end.isAfter(range.end),
  }
}

/**
 * Shifts a raw date value by an amount of units and returns it in the format of the
 * field.
 */
export function shiftDateValue(value, amount, unit, includeTime) {
  const shifted = moment.utc(value).add(amount, unit)
  return includeTime ? shifted.toISOString() : shifted.format('YYYY-MM-DD')
}

/**
 * Converts a horizontal pixel offset into an amount of step units.
 */
export function pixelsToSteps(pixels, range, width, step) {
  const stepMs = moment.duration(1, step).asMilliseconds()
  const msPerPixel = range.end.diff(range.start) / width
  return Math.round((pixels * msPerPixel) / stepMs)
}
