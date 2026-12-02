import { getBaseColors } from '@baserow/modules/core/utils/colors'
import {
  convertChartJsType,
  getSliceColors,
  isPieType,
} from '@baserow/modules/dashboard_charts/utils/chart'

const OTHER_VALUES = 'OTHER_VALUES'

const seriesKey = (series) =>
  `field_${series.field_id}_${series.aggregation_type}`

/**
 * The property of a result row that holds the value of a series. The backend
 * names it with a human result name and the schema metadata tells which.
 */
const getResultKey = (dataSource, series) => {
  const key = seriesKey(series)
  const properties = dataSource?.schema?.items?.properties || {}
  return properties[key]?.metadata?.result_name || key
}

/**
 * "<field name> (<aggregation name>)". Only the field to group by is in the
 * context of the data source, the name of the others comes from the schema.
 */
const getSeriesLabel = (dataSource, series, aggregationName) => {
  const properties = dataSource?.schema?.items?.properties || {}
  const fields = dataSource?.context_data?.fields || {}
  const fieldName =
    fields[`field_${series.field_id}`]?.name ||
    properties[seriesKey(series)]?.metadata?.field_name ||
    properties[seriesKey(series)]?.title ||
    `#${series.field_id}`
  return `${fieldName} (${aggregationName})`
}

const getGroupField = (dataSource) => {
  const groupBy = (dataSource?.aggregation_group_bys || [])[0]
  if (!groupBy) {
    return null
  }
  const fields = dataSource?.context_data?.fields || {}
  return groupBy.field_id ? fields[`field_${groupBy.field_id}`] : null
}

const toNumber = (value) => {
  if (value === null || value === undefined || value === '') {
    return null
  }
  const number = Number(value)
  return Number.isNaN(number) ? null : number
}

/**
 * The label of the group of a result row.
 */
const getGroupLabel = (row, dataSource, { $registry, $t }) => {
  if (row.id === OTHER_VALUES) {
    return $t('chart.other')
  }
  const field = getGroupField(dataSource)
  const value = field ? row[field.name] : undefined
  if (field && (value === null || value === undefined || value === '')) {
    return $t('chart.empty')
  }
  if (field && $registry.exists('chartFieldFormatting', field.type)) {
    return $registry
      .get('chartFieldFormatting', field.type)
      .format(value, field, { $t })
  }
  if (typeof value === 'boolean') {
    return value ? $t('chart.true') : $t('chart.false')
  }
  if (Array.isArray(value)) {
    return value.map((item) => item?.value ?? item?.name ?? item).join(', ')
  }
  if (value && typeof value === 'object') {
    return value.value ?? value.name ?? String(value.id)
  }
  // Grouped by the row id, or the value is the unique label of the row.
  return value !== undefined ? String(value) : String(row.id)
}

/**
 * Builds the Chart.js data of a chart widget from what the grouped aggregate
 * data source returned.
 *
 * @param {object} dataSource The data source in the store.
 * @param {object} dataSourceData What the dispatch returned, `{results}`.
 * @param {Array} seriesConfig The `series_config` of the widget.
 * @param {object} context `{ $registry, $t, defaultType }`.
 * @returns {object} `{ labels, datasets }` for Chart.js.
 */
export const getDashboardChartData = ({
  dataSource,
  dataSourceData,
  seriesConfig = [],
  $registry,
  $t,
  defaultType = 'bar',
}) => {
  const rows = dataSourceData?.results || []
  const series = (dataSource?.aggregation_series || []).filter(
    (item) => item.field_id && item.aggregation_type && !item.trashed
  )
  if (!rows.length || !series.length) {
    return { datasets: [] }
  }

  const baseColors = getBaseColors()
  const grouped = Boolean((dataSource.aggregation_group_bys || []).length)
  const context = { $registry, $t }

  const describe = (item, index) => {
    const config = seriesConfig.find((c) => c.series_id === item.id)
    const type = convertChartJsType(config?.series_chart_type || defaultType)
    const aggregation = $registry.exists(
      'viewAggregation',
      item.aggregation_type
    )
      ? $registry.get('viewAggregation', item.aggregation_type).getName()
      : item.aggregation_type
    return {
      type,
      color: config?.series_color || baseColors[index % baseColors.length],
      label: getSeriesLabel(dataSource, item, aggregation),
      values: rows.map((row) => toNumber(row[getResultKey(dataSource, item)])),
    }
  }
  const described = series.map(describe)
  const pie = isPieType(described[0].type)

  if (!grouped && pie) {
    // One slice for each series.
    const values = described.map((item) => item.values[0])
    return {
      labels: described.map((item) => item.label),
      datasets: [
        {
          type: described[0].type,
          label: '',
          data: values,
          backgroundColor: described.map((item) => item.color),
          borderColor: described.map((item) => item.color),
        },
      ],
    }
  }

  const labels = grouped
    ? rows.map((row) => getGroupLabel(row, dataSource, context))
    : ['']

  return {
    labels,
    datasets: described.map((item, index) => {
      const data = grouped ? item.values : [item.values[0]]
      const dataset = { type: item.type, label: item.label, data }
      if (pie) {
        const custom = seriesConfig.find(
          (c) => c.series_id === series[index].id
        )?.series_color
        const colors = custom
          ? getSliceColors(custom, data.length)
          : data.map((_, i) => baseColors[(i + index) % baseColors.length])
        dataset.backgroundColor = colors
        dataset.borderColor = colors
      } else {
        dataset.backgroundColor = item.color
        dataset.borderColor = item.color
        dataset.hoverBackgroundColor = item.color
      }
      return dataset
    }),
  }
}
