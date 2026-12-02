import { describe, expect, test, vi } from 'vitest'

import {
  ChartWidgetType,
  PieChartWidgetType,
} from '@baserow/modules/dashboard_charts/widgetTypes'
import { LocalBaserowGroupedAggregateRowsServiceType } from '@baserow/modules/dashboard_charts/serviceTypes'
import { GROUPED_AGGREGATION_IDS } from '@baserow/modules/dashboard_charts/groupedAggregationTypes'

const dispatch = vi.fn()
const app = {
  $i18n: { t: (key) => key },
  $store: { dispatch },
}

describe('chart widget types', () => {
  test('the chart has bar and line variations', () => {
    const type = new ChartWidgetType({ app })
    expect(type.getType()).toBe('chart')
    expect(type.initialGridSize).toEqual({ width: 6, height: 9 })
    expect(type.variations.map((v) => v.params)).toEqual([
      { default_series_chart_type: 'Bar' },
      { default_series_chart_type: 'Line' },
    ])
    expect(type.variations.map((v) => v.dropdownIcon)).toEqual([
      'baserow-icon-bar-chart',
      'baserow-icon-line-chart',
    ])
  })

  test('the pie chart has pie and doughnut variations', () => {
    const type = new PieChartWidgetType({ app })
    expect(type.getType()).toBe('pie_chart')
    expect(type.initialGridSize).toEqual({ width: 3, height: 9 })
    expect(type.variations.map((v) => v.params)).toEqual([
      { default_series_chart_type: 'Pie' },
      { default_series_chart_type: 'Doughnut' },
    ])
  })

  test('configures the series of an updated data source that have none', async () => {
    dispatch.mockClear()
    const type = new ChartWidgetType({ app })
    const widget = {
      id: 5,
      default_series_chart_type: 'Line',
      series_config: [{ series_id: 1, series_chart_type: 'Bar' }],
    }
    await type.dataSourceUpdated(widget, {
      aggregation_series: [{ id: 1 }, { id: 2 }, { field_id: 3 }],
    })
    expect(dispatch).toHaveBeenCalledWith('dashboardApplication/updateWidget', {
      widgetId: 5,
      values: {
        series_config: [
          { series_id: 1, series_chart_type: 'Bar' },
          { series_id: 2, series_chart_type: 'Line' },
        ],
      },
      originalValues: {
        series_config: [{ series_id: 1, series_chart_type: 'Bar' }],
      },
    })

    dispatch.mockClear()
    await type.dataSourceUpdated(widget, { aggregation_series: [{ id: 1 }] })
    expect(dispatch).not.toHaveBeenCalled()
  })
})

describe('LocalBaserowGroupedAggregateRowsServiceType', () => {
  const type = new LocalBaserowGroupedAggregateRowsServiceType({
    app: { ...app, $store: { getters: {} } },
  })

  test('is a list of buckets identified by their label', () => {
    expect(type.getType()).toBe('local_baserow_grouped_aggregate_rows')
    expect(type.returnsList({})).toBe(true)
    expect(type.getRecordNameFromId({}, 'OTHER_VALUES (2)')).toBe(
      'chart.other (2)'
    )
    expect(type.getRecordNameFromId({}, 'a')).toBe('a')
  })

  test('maps technical properties to the result names', () => {
    const service = {
      schema: {
        items: {
          properties: {
            field_1_sum: { metadata: { result_name: 'Amount sum' } },
          },
        },
      },
    }
    expect(type.getResultPropertyName(service, 'field_1_sum')).toBe(
      'Amount sum'
    )
    expect(type.getResultPropertyName(service, 'id')).toBe('id')
  })

  test('reports what is missing in the configuration', () => {
    const error = (service) => type.getErrorMessage({ service })
    expect(error({ table_id: null })).toBe('serviceType.errorNoTableSelected')
    expect(error({ table_id: 1, aggregation_series: [] })).toBe(
      'serviceType.errorNoAggregationSeriesDefined'
    )
    expect(
      error({
        table_id: 1,
        aggregation_series: [{ field_id: 1, aggregation_type: '' }],
      })
    ).toBe('serviceType.errorIncompleteAggregationSeries')
    expect(
      error({
        table_id: 1,
        aggregation_series: [
          { field_id: 1, aggregation_type: 'sum', trashed: true },
        ],
      })
    ).toBe('serviceType.errorTrashedAggregationField')
  })

  test('a new table clears everything that refers to the old one', () => {
    const values = type.beforeUpdate(
      { table_id: 2 },
      { table_id: 1, aggregation_series: [{ id: 1 }] }
    )
    expect(values).toMatchObject({
      aggregation_series: [],
      aggregation_group_bys: [],
      aggregation_sorts: [],
      filters: [],
    })
  })

  test('the aggregations are the ones of the backend', () => {
    expect(GROUPED_AGGREGATION_IDS).toHaveLength(17)
    expect(GROUPED_AGGREGATION_IDS).not.toContain('distribution')
  })
})
