import { DashboardChartsPlugin } from '@baserow/modules/dashboard_charts/plugins'
import {
  ChartWidgetType,
  PieChartWidgetType,
} from '@baserow/modules/dashboard_charts/widgetTypes'
import { LocalBaserowGroupedAggregateRowsServiceType } from '@baserow/modules/dashboard_charts/serviceTypes'
import { groupedAggregationTypes } from '@baserow/modules/dashboard_charts/groupedAggregationTypes'
import {
  SingleSelectChartFieldFormattingType,
  MultipleSelectChartFieldFormattingType,
} from '@baserow/modules/dashboard_charts/chartFieldFormattingTypes'

export default defineNuxtPlugin({
  name: 'dashboard_charts',
  dependsOn: ['core', 'store', 'dashboard'],
  setup(nuxtApp) {
    const { $registry } = nuxtApp
    const context = { app: nuxtApp }

    $registry.register('plugin', new DashboardChartsPlugin(context))

    $registry.registerNamespace('groupedAggregation')
    groupedAggregationTypes.forEach((Type) =>
      $registry.register('groupedAggregation', new Type(context))
    )

    $registry.registerNamespace('chartFieldFormatting')
    $registry.register(
      'chartFieldFormatting',
      new SingleSelectChartFieldFormattingType(context)
    )
    $registry.register(
      'chartFieldFormatting',
      new MultipleSelectChartFieldFormattingType(context)
    )

    $registry.register(
      'service',
      new LocalBaserowGroupedAggregateRowsServiceType(context)
    )

    $registry.register('dashboardWidget', new ChartWidgetType(context))
    $registry.register('dashboardWidget', new PieChartWidgetType(context))
  },
})
