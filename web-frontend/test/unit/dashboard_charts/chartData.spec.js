import { describe, expect, test } from 'vitest'

import { getDashboardChartData } from '@baserow/modules/dashboard_charts/dashboard/chartData'
import {
  convertChartJsType,
  getSliceColors,
  shadeColor,
} from '@baserow/modules/dashboard_charts/utils/chart'
import {
  MultipleSelectChartFieldFormattingType,
  SingleSelectChartFieldFormattingType,
} from '@baserow/modules/dashboard_charts/chartFieldFormattingTypes'

const $t = (key) => key
const singleSelect = new SingleSelectChartFieldFormattingType({ app: {} })
const multipleSelect = new MultipleSelectChartFieldFormattingType({ app: {} })

const $registry = {
  exists: (namespace, type) =>
    (namespace === 'viewAggregation' && type === 'sum') ||
    (namespace === 'chartFieldFormatting' &&
      ['single_select', 'multiple_select'].includes(type)),
  get: (namespace, type) => {
    if (namespace === 'viewAggregation') return { getName: () => 'Sum' }
    return type === 'single_select' ? singleSelect : multipleSelect
  },
}

const dataSource = (extra = {}) => ({
  aggregation_series: [{ id: 1, field_id: 10, aggregation_type: 'sum' }],
  aggregation_group_bys: [{ field_id: 11 }],
  schema: {
    items: {
      properties: {
        field_10_sum: {
          title: 'Amount',
          metadata: { result_name: 'Amount sum' },
        },
      },
    },
  },
  context_data: { fields: { field_11: { name: 'Kind', type: 'text' } } },
  ...extra,
})

const build = (source, results, seriesConfig = [], defaultType = 'Bar') =>
  getDashboardChartData({
    dataSource: source,
    dataSourceData: { results },
    seriesConfig,
    defaultType,
    $registry,
    $t,
  })

describe('convertChartJsType', () => {
  test('lower cases the type of the backend', () => {
    expect(convertChartJsType('Doughnut')).toBe('doughnut')
    expect(convertChartJsType(undefined)).toBe('bar')
  })
})

describe('slice colors', () => {
  test('the first slice has the exact color', () => {
    const colors = getSliceColors('#336699', 4)
    expect(colors[0]).toBe('#336699')
    expect(new Set(colors).size).toBe(4)
  })

  test('shades towards black and white', () => {
    expect(shadeColor('#808080', -1)).toBe('#000000')
    expect(shadeColor('#808080', 1)).toBe('#ffffff')
  })
})

describe('getDashboardChartData', () => {
  test('is empty without results', () => {
    expect(build(dataSource(), [])).toEqual({ datasets: [] })
  })

  test('draws a dataset for every series with the labels of the groups', () => {
    const data = build(
      dataSource(),
      [
        { id: 'a', Kind: 'a', 'Amount sum': '5' },
        { id: 'OTHER_VALUES', Kind: 'OTHER_VALUES', 'Amount sum': '4' },
        { id: '-', Kind: null, 'Amount sum': null },
      ],
      [{ series_id: 1, series_chart_type: 'Line', series_color: '#ff0000' }]
    )
    expect(data.labels).toEqual(['a', 'chart.other', 'chart.empty'])
    expect(data.datasets).toHaveLength(1)
    expect(data.datasets[0]).toMatchObject({
      type: 'line',
      label: 'Amount (Sum)',
      data: [5, 4, null],
      backgroundColor: '#ff0000',
      borderColor: '#ff0000',
    })
  })

  test('uses an automatic color and the default type without config', () => {
    const data = build(dataSource(), [
      { id: 'a', Kind: 'a', 'Amount sum': '1' },
    ])
    expect(data.datasets[0].type).toBe('bar')
    expect(data.datasets[0].backgroundColor).toMatch(/^#/)
  })

  test('uses one label without group by, a slice for each series in a pie', () => {
    const source = dataSource({ aggregation_group_bys: [] })
    const bar = build(source, [{ id: 'Result', 'Amount sum': '9' }])
    expect(bar.labels).toEqual([''])
    expect(bar.datasets[0].data).toEqual([9])

    const pie = build(
      source,
      [{ id: 'Result', 'Amount sum': '9' }],
      [{ series_id: 1, series_chart_type: 'Pie' }],
      'Pie'
    )
    expect(pie.labels).toEqual(['Amount (Sum)'])
    expect(pie.datasets).toHaveLength(1)
    expect(pie.datasets[0].type).toBe('pie')
    expect(pie.datasets[0].data).toEqual([9])
  })

  test('colors each slice of a grouped pie', () => {
    const data = build(
      dataSource(),
      [
        { id: 'a', Kind: 'a', 'Amount sum': '1' },
        { id: 'b', Kind: 'b', 'Amount sum': '2' },
      ],
      [
        {
          series_id: 1,
          series_chart_type: 'Doughnut',
          series_color: '#336699',
        },
      ],
      'Doughnut'
    )
    expect(data.datasets[0].type).toBe('doughnut')
    expect(data.datasets[0].backgroundColor).toHaveLength(2)
    expect(data.datasets[0].backgroundColor[0]).toBe('#336699')
  })

  test('formats the values of select fields', () => {
    const source = dataSource({
      context_data: {
        fields: {
          field_11: {
            name: 'Kind',
            type: 'single_select',
            select_options: [{ id: 3, value: 'Three' }],
          },
        },
      },
    })
    const data = build(source, [
      { id: 'Three', Kind: { id: 3, value: 'Three' }, 'Amount sum': '1' },
      { id: 'x', Kind: 3, 'Amount sum': '2' },
    ])
    expect(data.labels).toEqual(['Three', 'Three'])
    expect(
      multipleSelect.format([{ value: 'A' }, { value: 'B' }], {}, { $t })
    ).toBe('A, B')
    expect(multipleSelect.format([], {}, { $t })).toBe('chart.empty')
  })
})
