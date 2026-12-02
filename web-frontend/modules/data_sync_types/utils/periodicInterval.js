const pad = (value) => String(value).padStart(2, '0')

const parseTime = (time) => {
  const [hours = '0', minutes = '0', seconds = '0'] = String(time).split(':')
  return [parseInt(hours, 10), parseInt(minutes, 10), parseInt(seconds, 10)]
}

/**
 * Converts a local `HH:MM` time of the day to the UTC `HH:MM:SS` time that is
 * sent to the backend. The offset of the provided reference date is used so that
 * the conversion is consistent for the current day.
 */
export function localTimeToUtc(time, reference = new Date()) {
  const [hours, minutes] = parseTime(time)
  const date = new Date(reference)
  date.setHours(hours, minutes, 0, 0)
  return `${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}:00`
}

/**
 * Converts the UTC `HH:MM:SS` time returned by the backend to a local `HH:MM`
 * time of the day.
 */
export function utcTimeToLocal(time, reference = new Date()) {
  const [hours, minutes] = parseTime(time)
  const date = new Date(reference)
  date.setUTCHours(hours, minutes, 0, 0)
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/**
 * The hourly interval only uses the minute of the hour, which is not affected by
 * the timezone, except for the few zones with a 30 or 45 minute offset. Therefore
 * the minute is converted like a time as well.
 */
export function localMinuteToUtcWhen(minute, reference = new Date()) {
  const utc = localTimeToUtc(`${reference.getHours()}:${minute}`, reference)
  const [, utcMinutes] = parseTime(utc)
  return `00:${pad(utcMinutes)}:00`
}

export function utcWhenToLocalMinute(when, reference = new Date()) {
  const [, minutes] = parseTime(when)
  const local = utcTimeToLocal(
    `${reference.getUTCHours()}:${minutes}`,
    reference
  )
  return parseInt(local.split(':')[1], 10)
}
