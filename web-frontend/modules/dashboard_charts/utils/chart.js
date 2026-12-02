/**
 * The backend names the way a series is drawn `Bar`, `Line`, `Pie` and
 * `Doughnut`. Chart.js wants them in lower case.
 *
 * @param {string} type The chart type as the backend names it.
 * @returns {string} The chart type for Chart.js.
 */
export const convertChartJsType = (type) => (type || 'bar').toLowerCase()

/** Whether the chart type of Chart.js draws slices of a whole. */
export const isPieType = (type) => ['pie', 'doughnut'].includes(type)

/**
 * Blends a hex color towards black or white.
 *
 * @param {string} hex The color like `#aabbcc`.
 * @param {number} amount From -1 (towards black) to 1 (towards white).
 */
export const shadeColor = (hex, amount) => {
  const value = hex.replace('#', '')
  const channels = [0, 2, 4].map((index) =>
    parseInt(value.slice(index, index + 2), 16)
  )
  const target = amount < 0 ? 0 : 255
  const ratio = Math.abs(amount)
  const mixed = channels.map((channel) =>
    Math.round(channel + (target - channel) * ratio)
  )
  return `#${mixed.map((c) => c.toString(16).padStart(2, '0')).join('')}`
}

/**
 * The colors of the slices of a pie. A custom color gives alternating darker
 * and lighter shades of it, the first slice has the exact color.
 *
 * @param {string} color The base color of the series.
 * @param {number} count The number of slices.
 */
export const getSliceColors = (color, count) => {
  return Array.from({ length: count }, (_, index) => {
    if (index === 0) {
      return color
    }
    const step = Math.ceil(index / 2)
    const amount = Math.min(0.65, step * 0.15)
    return shadeColor(color, index % 2 === 1 ? -amount : amount)
  })
}
