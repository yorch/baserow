import {
  CONNECTION_ERRORS,
  ROW_ERRORS,
  areRuleValuesValid,
  buildRulePayload,
  getConnectionError,
  getConnectionPath,
  getFieldCandidates,
  getRowError,
  isDependencyLinkField,
  isDurationField,
  isFieldInRule,
  isFieldSuitableForRule,
  isStartEndField,
  roundedPath,
} from '@baserow/modules/date_dependency/utils/dateDependency'

const DAY = 86400

const date = (id, extra = {}) => ({
  id,
  type: 'date',
  date_include_time: false,
  ...extra,
})

describe('field filters', () => {
  test('start and end fields are writable dates without time', () => {
    expect(isStartEndField(date(1))).toBe(true)
    expect(isStartEndField(date(1, { date_include_time: true }))).toBe(false)
    expect(isStartEndField(date(1, { read_only: true }))).toBe(false)
    expect(isStartEndField({ id: 1, type: 'text' })).toBe(false)
  })

  test('the duration field must use the "d h" format', () => {
    expect(
      isDurationField({ id: 1, type: 'duration', duration_format: 'd h' })
    ).toBe(true)
    expect(
      isDurationField({ id: 1, type: 'duration', duration_format: 'h:mm' })
    ).toBe(false)
    expect(isDurationField({ id: 1, type: 'number' })).toBe(false)
  })

  test('the link row field must be self referencing', () => {
    const link = { id: 1, type: 'link_row', link_row_table_id: 7 }
    expect(isDependencyLinkField(link, 7)).toBe(true)
    expect(isDependencyLinkField(link, 8)).toBe(false)
    expect(isDependencyLinkField({ id: 1, type: 'text' }, 7)).toBe(false)
  })

  test('getFieldCandidates groups the compatible fields', () => {
    const fields = [
      date(1),
      date(2, { date_include_time: true }),
      { id: 3, type: 'duration', duration_format: 'd h' },
      { id: 4, type: 'duration', duration_format: 'h:mm' },
      { id: 5, type: 'link_row', link_row_table_id: 7 },
      { id: 6, type: 'link_row', link_row_table_id: 8 },
    ]
    const candidates = getFieldCandidates(fields, 7)
    expect(candidates.dates.map((f) => f.id)).toEqual([1])
    expect(candidates.durations.map((f) => f.id)).toEqual([3])
    expect(candidates.links.map((f) => f.id)).toEqual([5])
    expect(isFieldSuitableForRule(fields[0], 7)).toBe(true)
    expect(isFieldSuitableForRule(fields[1], 7)).toBe(false)
    expect(isFieldSuitableForRule(fields[5], 7)).toBe(false)
  })

  test('isFieldInRule checks the four configured fields', () => {
    const rule = {
      start_date_field_id: 1,
      end_date_field_id: 2,
      duration_field_id: 3,
      dependency_linkrow_field_id: null,
    }
    expect(isFieldInRule(rule, { id: 2 })).toBe(true)
    expect(isFieldInRule(rule, { id: 9 })).toBe(false)
    expect(isFieldInRule(null, { id: 1 })).toBe(false)
  })
})

describe('rule payload', () => {
  const values = {
    isActive: true,
    startDateFieldId: 1,
    endDateFieldId: 2,
    durationFieldId: 3,
    linkRowFieldId: 4,
  }

  test('contains the fields of an active rule', () => {
    expect(buildRulePayload(values)).toEqual({
      type: 'date_dependency',
      is_active: true,
      start_date_field_id: 1,
      end_date_field_id: 2,
      duration_field_id: 3,
      dependency_linkrow_field_id: 4,
    })
    expect(
      buildRulePayload({ ...values, linkRowFieldId: null })
        .dependency_linkrow_field_id
    ).toBeNull()
  })

  test('only sends is_active for a disabled rule', () => {
    expect(buildRulePayload({ ...values, isActive: false })).toEqual({
      type: 'date_dependency',
      is_active: false,
    })
  })

  test('validates the values', () => {
    expect(areRuleValuesValid(values)).toBe(true)
    expect(areRuleValuesValid({ ...values, durationFieldId: null })).toBe(false)
    expect(areRuleValuesValid({ ...values, endDateFieldId: 1 })).toBe(false)
    expect(areRuleValuesValid({ isActive: false })).toBe(true)
  })
})

describe('getRowError', () => {
  test('returns null for a consistent row', () => {
    expect(getRowError('2026-03-01', '2026-03-05', 5 * DAY)).toBeNull()
    expect(getRowError('2026-03-01', '2026-03-01', DAY)).toBeNull()
  })

  test.each([
    [null, '2026-03-05', 5 * DAY, ROW_ERRORS.START_EMPTY],
    ['2026-03-01', null, 5 * DAY, ROW_ERRORS.END_EMPTY],
    ['2026-03-05', '2026-03-01', 5 * DAY, ROW_ERRORS.END_BEFORE_START],
    ['2026-03-01', '2026-03-05', null, ROW_ERRORS.DURATION_EMPTY],
    ['2026-03-01', '2026-03-05', 0, ROW_ERRORS.DURATION_INVALID],
    ['2026-03-01', '2026-03-05', 5 * DAY + 3600, ROW_ERRORS.DURATION_INVALID],
    ['2026-03-01', '2026-03-05', 3 * DAY, ROW_ERRORS.DURATION_MISMATCH],
  ])('%s %s %s', (start, end, duration, expected) => {
    expect(getRowError(start, end, duration)).toBe(expected)
  })
})

describe('getConnectionError', () => {
  const row = (start, end, days) => ({
    start,
    end,
    duration: days * DAY,
  })

  test('a successor that starts after the predecessor ends is valid', () => {
    expect(
      getConnectionError(
        row('2026-03-01', '2026-03-03', 3),
        row('2026-03-04', '2026-03-05', 2)
      )
    ).toBeNull()
  })

  test('detects an overlap', () => {
    expect(
      getConnectionError(
        row('2026-03-01', '2026-03-03', 3),
        row('2026-03-03', '2026-03-05', 3)
      )
    ).toBe(CONNECTION_ERRORS.OVERLAP)
  })

  test('reports which side is invalid', () => {
    const valid = row('2026-03-01', '2026-03-03', 3)
    const invalid = { start: '2026-03-04', end: null, duration: null }
    expect(getConnectionError(valid, invalid)).toBe(
      CONNECTION_ERRORS.CHILD_INVALID
    )
    expect(
      getConnectionError(invalid, row('2026-03-10', '2026-03-10', 1))
    ).toBe(CONNECTION_ERRORS.PARENT_INVALID)
  })
})

describe('connection paths', () => {
  test('roundedPath rounds the corners', () => {
    const path = roundedPath(
      [
        { x: 0, y: 0 },
        { x: 100, y: 0 },
        { x: 100, y: 100 },
      ],
      10
    )
    expect(path).toBe('M 0 0 L 90 0 Q 100 0 100 10 L 100 100')
  })

  test('roundedPath shrinks the radius of short segments', () => {
    const path = roundedPath(
      [
        { x: 0, y: 0 },
        { x: 10, y: 0 },
        { x: 10, y: 10 },
      ],
      10
    )
    expect(path).toBe('M 0 0 L 5 0 Q 10 0 10 5 L 10 10')
  })

  test('roundedPath of a single point is empty', () => {
    expect(roundedPath([{ x: 1, y: 1 }])).toBe('')
  })

  test('a successor far enough to the right is connected with one bend', () => {
    const parent = { left: 0, width: 100, top: 0, height: 32 }
    const child = { left: 200, width: 50, top: 32, height: 32 }
    const { path, arrow } = getConnectionPath(parent, child)
    expect(path.startsWith('M 100 16')).toBe(true)
    // ends where the arrow starts, 8px before the successor
    expect(path.endsWith('L 192 48')).toBe(true)
    expect(arrow).toBe('200,48 192,45.5 192,50.5')
  })

  test('an overlapping successor is connected between the rows', () => {
    const parent = { left: 0, width: 100, top: 0, height: 32 }
    const child = { left: 50, width: 50, top: 32, height: 32 }
    const { path } = getConnectionPath(parent, child)
    // goes right, down to the border between the rows, left and down again
    expect(path).toContain('116')
    expect(path).toContain('34')
    expect(path.endsWith('L 42 48')).toBe(true)
  })

  test('a successor above the predecessor routes upwards', () => {
    const parent = { left: 0, width: 100, top: 32, height: 32 }
    const child = { left: 50, width: 50, top: 0, height: 32 }
    const { path } = getConnectionPath(parent, child)
    expect(path.startsWith('M 100 48')).toBe(true)
    expect(path.endsWith('L 42 16')).toBe(true)
  })
})
