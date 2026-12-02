import { getBaseColors, resolveColor } from '@baserow/modules/core/utils/colors'

/**
 * Coerces a resolved formula value into a list. A comma separated string is
 * accepted too, as that is what the formula of a literal list resolves to.
 */
export const toList = (value) => {
  if (value === null || value === undefined || value === '') {
    return []
  }
  if (Array.isArray(value)) {
    return value
  }
  if (typeof value === 'string') {
    return value.split(',').map((item) => item.trim())
  }
  return [value]
}

/** A finite number, or `null` for blank and non numeric values. */
export const toFiniteNumber = (value) => {
  if (value === null || value === undefined || value === '') {
    return null
  }
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

/**
 * Builds the Chart.js data of a graph element.
 *
 * @param {object} options
 * @param {Function} options.resolve Resolves a formula of the element.
 * @param {object} options.element The graph element.
 * @param {object} options.colorVariables The color variables of the theme.
 * @param {Function} options.t Translates a key.
 * @returns {object} The Chart.js `data`, without datasets when there is
 *   nothing to display.
 */
export const getGraphChartData = ({
  resolve,
  element,
  colorVariables = {},
  t,
}) => {
  const labels = toList(resolve(element.labels)).map((label) => String(label))
  const baseColors = getBaseColors()

  const datasets = (element.series || [])
    .map((series, index) => {
      const data = toList(resolve(series.values)).map(toFiniteNumber)
      const label =
        String(resolve(series.label) ?? '').trim() ||
        t('graphElement.series', { number: index + 1 })
      const color =
        (series.color && resolveColor(series.color, colorVariables)) ||
        baseColors[index % baseColors.length]
      const isLine = series.chart_type === 'LINE'
      return {
        type: isLine ? 'line' : 'bar',
        label,
        data,
        borderColor: color,
        backgroundColor: color,
        ...(isLine ? { tension: 0.3 } : {}),
      }
    })
    // A series without any value isn't drawn.
    .filter((dataset) => dataset.data.some((value) => value !== null))

  return { labels, datasets }
}
