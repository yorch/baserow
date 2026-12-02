import {
  localMinuteToUtcWhen,
  localTimeToUtc,
  utcTimeToLocal,
  utcWhenToLocalMinute,
} from '@baserow/modules/data_sync_types/utils/periodicInterval'

describe('periodic interval time conversion', () => {
  const reference = new Date(2024, 5, 15, 12, 0, 0)

  test('local time becomes the matching UTC time', () => {
    const local = new Date(reference)
    local.setHours(9, 30, 0, 0)
    const expected = `${String(local.getUTCHours()).padStart(2, '0')}:${String(
      local.getUTCMinutes()
    ).padStart(2, '0')}:00`
    expect(localTimeToUtc('09:30', reference)).toBe(expected)
  })

  test('UTC time becomes the matching local time', () => {
    const utc = new Date(reference)
    utc.setUTCHours(23, 15, 0, 0)
    const expected = `${String(utc.getHours()).padStart(2, '0')}:${String(
      utc.getMinutes()
    ).padStart(2, '0')}`
    expect(utcTimeToLocal('23:15:00', reference)).toBe(expected)
  })

  test('daily time round trips', () => {
    for (const time of ['00:00', '08:45', '23:59']) {
      expect(utcTimeToLocal(localTimeToUtc(time, reference), reference)).toBe(
        time
      )
    }
  })

  test('hourly minute round trips and is formatted for the backend', () => {
    for (const minute of [0, 7, 30, 59]) {
      const when = localMinuteToUtcWhen(minute, reference)
      expect(when).toMatch(/^00:\d{2}:00$/)
      expect(utcWhenToLocalMinute(when, reference)).toBe(minute)
    }
  })
})
