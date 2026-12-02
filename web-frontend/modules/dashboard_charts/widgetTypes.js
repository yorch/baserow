import { DataSourceWidgetType } from '@baserow/modules/dashboard/widgetTypes'
import ChartWidget from '@baserow/modules/dashboard_charts/components/widget/ChartWidget'
import ChartWidgetSettings from '@baserow/modules/dashboard_charts/components/widget/ChartWidgetSettings'
import PieChartWidgetSettings from '@baserow/modules/dashboard_charts/components/widget/PieChartWidgetSettings'
import BarChartSvg from '@baserow/modules/dashboard_charts/assets/images/widgets/bar_chart_widget.svg?url'
import LineChartSvg from '@baserow/modules/dashboard_charts/assets/images/widgets/line_chart_widget.svg?url'
import PieChartSvg from '@baserow/modules/dashboard_charts/assets/images/widgets/pie_chart_widget.svg?url'
import DoughnutChartSvg from '@baserow/modules/dashboard_charts/assets/images/widgets/doughnut_chart_widget.svg?url'

/**
 * The widgets that draw the result of a grouped aggregate data source. Each
 * series of the data source has a `series_config` entry in the widget that holds
 * the way it is drawn and its color.
 */
export class ChartBaseWidgetType extends DataSourceWidgetType {
  get component() {
    return ChartWidget
  }

  get showHeaderBorder() {
    return false
  }

  /**
   * Gives every series of the data source that has no configuration yet one
   * with the default chart type of the widget. Called by the store once a data
   * source was saved.
   */
  async dataSourceUpdated(widget, dataSource) {
    const series = dataSource?.aggregation_series || []
    const known = new Set((widget.series_config || []).map((c) => c.series_id))
    const missing = series.filter((item) => item.id && !known.has(item.id))
    if (!missing.length) {
      return
    }
    const seriesConfig = [
      ...(widget.series_config || []),
      ...missing.map((item) => ({
        series_id: item.id,
        series_chart_type: widget.default_series_chart_type,
      })),
    ]
    await this.app.$store.dispatch('dashboardApplication/updateWidget', {
      widgetId: widget.id,
      values: { series_config: seriesConfig },
      originalValues: { series_config: widget.series_config || [] },
    })
  }
}

export class ChartWidgetType extends ChartBaseWidgetType {
  static getType() {
    return 'chart'
  }

  get initialGridSize() {
    return { width: 6, height: 9 }
  }

  get name() {
    return this.app.$i18n.t('chartWidget.name')
  }

  get settingsComponent() {
    return ChartWidgetSettings
  }

  get variations() {
    const { $i18n: i18n } = this.app
    return [
      {
        name: i18n.t('chartWidget.bar'),
        description: i18n.t('chartWidget.barDescription'),
        createWidgetImage: BarChartSvg,
        type: this,
        params: { default_series_chart_type: 'Bar' },
        dropdownIcon: 'baserow-icon-bar-chart',
      },
      {
        name: i18n.t('chartWidget.line'),
        description: i18n.t('chartWidget.lineDescription'),
        createWidgetImage: LineChartSvg,
        type: this,
        params: { default_series_chart_type: 'Line' },
        dropdownIcon: 'baserow-icon-line-chart',
      },
    ]
  }
}

export class PieChartWidgetType extends ChartBaseWidgetType {
  static getType() {
    return 'pie_chart'
  }

  get initialGridSize() {
    return { width: 3, height: 9 }
  }

  get name() {
    return this.app.$i18n.t('pieChartWidget.name')
  }

  get settingsComponent() {
    return PieChartWidgetSettings
  }

  get variations() {
    const { $i18n: i18n } = this.app
    return [
      {
        name: i18n.t('pieChartWidget.pie'),
        description: i18n.t('pieChartWidget.pieDescription'),
        createWidgetImage: PieChartSvg,
        type: this,
        params: { default_series_chart_type: 'Pie' },
        dropdownIcon: 'baserow-icon-pie-chart',
      },
      {
        name: i18n.t('pieChartWidget.doughnut'),
        description: i18n.t('pieChartWidget.doughnutDescription'),
        createWidgetImage: DoughnutChartSvg,
        type: this,
        params: { default_series_chart_type: 'Doughnut' },
        dropdownIcon: 'baserow-icon-donut-chart',
      },
    ]
  }
}
