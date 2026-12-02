import moment from '@baserow/modules/core/moment'

export const DATE_DEPENDENCY_RULE_TYPE = 'date_dependency'
export const DURATION_FORMAT = 'd h'
export const SET_FIELD_RULES_OPERATION =
  'database.table.field_rules.set_field_rules'
export const READ_FIELD_RULES_OPERATION =
  'database.table.field_rules.read_field_rules'
export const SECONDS_PER_DAY = 86400

// Geometry of the connections drawn on the timeline.
export const CONNECTION_RADIUS = 10
export const CONNECTION_OFFSET = 16
export const ARROW_LENGTH = 8
export const ARROW_HEIGHT = 5

/**
 * Only the end-to-start connection and calendar days are implemented. The advanced
 * settings (rescheduling logic, buffer, connection type and weekends) are neither
 * offered in the UI nor exposed by the API.
 */

/** A date field without time that can be written. */
export function isStartEndField(field) {
  return field.type === 'date' && !field.date_include_time && !field.read_only
}

/** A duration field using the "d h" format that can be written. */
export function isDurationField(field) {
  return (
    field.type === 'duration' &&
    field.duration_format === DURATION_FORMAT &&
    !field.read_only
  )
}

/** A link row field that points to the table it lives in. */
export function isDependencyLinkField(field, tableId) {
  return field.type === 'link_row' && field.link_row_table_id === tableId
}

/**
 * Returns the fields that can be chosen for each part of the rule.
 */
export function getFieldCandidates(fields, tableId) {
  return {
    dates: fields.filter(isStartEndField),
    durations: fields.filter(isDurationField),
    links: fields.filter((field) => isDependencyLinkField(field, tableId)),
  }
}

export const RULE_FIELD_KEYS = [
  'start_date_field_id',
  'end_date_field_id',
  'duration_field_id',
  'dependency_linkrow_field_id',
]

/** Whether the field is one of the fields the rule is configured with. */
export function isFieldInRule(rule, field) {
  if (!rule || !field) {
    return false
  }
  return RULE_FIELD_KEYS.some((key) => rule[key] === field.id)
}

/**
 * Whether the field could be used by a rule. Used to decide if the "configure date
 * dependencies" item is shown in the context menu of a field.
 */
export function isFieldSuitableForRule(field, tableId) {
  return (
    isStartEndField(field) ||
    isDurationField(field) ||
    isDependencyLinkField(field, tableId)
  )
}

/** Returns the first date dependency rule of a table from the field rules store. */
export function getDateDependencyRule(store, tableId) {
  const rules = store.getters['fieldRules/getRulesByType']({
    tableId,
    ruleType: DATE_DEPENDENCY_RULE_TYPE,
  })
  return rules.length > 0 ? rules[0] : null
}

/**
 * Builds the payload for the field rules endpoints. All the other values are
 * ignored by the backend if the rule is disabled.
 */
export function buildRulePayload(values) {
  const payload = {
    type: DATE_DEPENDENCY_RULE_TYPE,
    is_active: values.isActive,
  }
  if (values.isActive) {
    payload.start_date_field_id = values.startDateFieldId
    payload.end_date_field_id = values.endDateFieldId
    payload.duration_field_id = values.durationFieldId
    payload.dependency_linkrow_field_id = values.linkRowFieldId || null
  }
  return payload
}

/** Whether the modal values can be saved. */
export function areRuleValuesValid(values) {
  if (!values.isActive) {
    return true
  }
  return (
    !!values.startDateFieldId &&
    !!values.endDateFieldId &&
    !!values.durationFieldId &&
    values.startDateFieldId !== values.endDateFieldId
  )
}

const toMoment = (value) => (value ? moment.utc(value, 'YYYY-MM-DD') : null)

/**
 * The reasons why the values of a row don't comply with the rule.
 */
export const ROW_ERRORS = {
  START_EMPTY: 'startEmpty',
  END_EMPTY: 'endEmpty',
  END_BEFORE_START: 'endBeforeStart',
  DURATION_EMPTY: 'durationEmpty',
  DURATION_INVALID: 'durationInvalid',
  DURATION_MISMATCH: 'durationMismatch',
}

/**
 * Checks the start, end and duration (in seconds) of a row.
 * @returns {string|null} one of `ROW_ERRORS` or `null` when the row is valid.
 */
export function getRowError(start, end, durationSeconds) {
  const startDate = toMoment(start)
  const endDate = toMoment(end)
  if (!startDate || !startDate.isValid()) {
    return ROW_ERRORS.START_EMPTY
  }
  if (!endDate || !endDate.isValid()) {
    return ROW_ERRORS.END_EMPTY
  }
  if (endDate.isBefore(startDate)) {
    return ROW_ERRORS.END_BEFORE_START
  }
  if (durationSeconds === null || durationSeconds === undefined) {
    return ROW_ERRORS.DURATION_EMPTY
  }
  if (
    durationSeconds < SECONDS_PER_DAY ||
    durationSeconds % SECONDS_PER_DAY !== 0
  ) {
    return ROW_ERRORS.DURATION_INVALID
  }
  const days = endDate.diff(startDate, 'days') + 1
  if (days * SECONDS_PER_DAY !== durationSeconds) {
    return ROW_ERRORS.DURATION_MISMATCH
  }
  return null
}

export const CONNECTION_ERRORS = {
  CHILD_INVALID: 'successorInvalid',
  PARENT_INVALID: 'predecessorInvalid',
  OVERLAP: 'predecessorEndAfterSuccessorStart',
}

/**
 * Returns why the connection between a predecessor and its successor is invalid
 * (`CONNECTION_ERRORS`) or `null`. The successor must start after the predecessor
 * ends (end to start).
 */
export function getConnectionError(parentValues, childValues) {
  if (getRowError(childValues.start, childValues.end, childValues.duration)) {
    return CONNECTION_ERRORS.CHILD_INVALID
  }
  if (
    getRowError(parentValues.start, parentValues.end, parentValues.duration)
  ) {
    return CONNECTION_ERRORS.PARENT_INVALID
  }
  if (!toMoment(childValues.start).isAfter(toMoment(parentValues.end))) {
    return CONNECTION_ERRORS.OVERLAP
  }
  return null
}

/**
 * Builds an SVG path through the points with rounded corners. The radius is
 * reduced when a segment is too short.
 */
export function roundedPath(points, radius = CONNECTION_RADIUS) {
  if (points.length < 2) {
    return ''
  }
  const parts = [`M ${points[0].x} ${points[0].y}`]
  for (let i = 1; i < points.length - 1; i++) {
    const prev = points[i - 1]
    const point = points[i]
    const next = points[i + 1]
    const lengthIn = Math.hypot(point.x - prev.x, point.y - prev.y)
    const lengthOut = Math.hypot(next.x - point.x, next.y - point.y)
    const r = Math.min(radius, lengthIn / 2, lengthOut / 2)
    if (r <= 0) {
      parts.push(`L ${point.x} ${point.y}`)
      continue
    }
    const inX = point.x - ((point.x - prev.x) / lengthIn) * r
    const inY = point.y - ((point.y - prev.y) / lengthIn) * r
    const outX = point.x + ((next.x - point.x) / lengthOut) * r
    const outY = point.y + ((next.y - point.y) / lengthOut) * r
    parts.push(`L ${inX} ${inY}`, `Q ${point.x} ${point.y} ${outX} ${outY}`)
  }
  const last = points[points.length - 1]
  parts.push(`L ${last.x} ${last.y}`)
  return parts.join(' ')
}

/**
 * Computes the path of a connection from the end of a predecessor bar to the start
 * of a successor bar. Both are `{ left, width, top, height }`. When the successor
 * doesn't start far enough after the predecessor ends, the path runs between the
 * rows. The path ends where the arrow head starts.
 *
 * @returns {{ path: string, arrow: string }}
 */
export function getConnectionPath(parent, child) {
  const startX = parent.left + parent.width
  const startY = parent.top + parent.height / 2
  const endX = child.left
  const endY = child.top + child.height / 2

  const points = [{ x: startX, y: startY }]
  if (endX - startX >= 2 * CONNECTION_OFFSET) {
    const midX = startX + CONNECTION_OFFSET
    points.push({ x: midX, y: startY }, { x: midX, y: endY })
  } else {
    const direction = endY >= startY ? 1 : -1
    const midY = startY + (direction * parent.height) / 2
    points.push(
      { x: startX + CONNECTION_OFFSET, y: startY },
      { x: startX + CONNECTION_OFFSET, y: midY },
      { x: endX - CONNECTION_OFFSET, y: midY },
      { x: endX - CONNECTION_OFFSET, y: endY }
    )
  }
  points.push({ x: endX - ARROW_LENGTH, y: endY })

  const arrow = [
    `${endX},${endY}`,
    `${endX - ARROW_LENGTH},${endY - ARROW_HEIGHT / 2}`,
    `${endX - ARROW_LENGTH},${endY + ARROW_HEIGHT / 2}`,
  ].join(' ')

  return { path: roundedPath(points), arrow }
}
