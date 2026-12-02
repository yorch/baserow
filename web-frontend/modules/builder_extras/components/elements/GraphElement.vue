<template>
  <div class="graph-element" :style="getStyleOverride('graph')">
    <Chart
      class="graph-element__chart"
      :data="chartData"
      :options="chartOptions"
    />
  </div>
</template>

<script>
import element from '@baserow/modules/builder/mixins/element'
import Chart from '@baserow/modules/dashboard_charts/components/Chart'
import { getGraphChartData } from '@baserow/modules/builder_extras/utils/graph'

export default {
  name: 'GraphElement',
  components: { Chart },
  mixins: [element],
  props: {
    /**
     * @type {Object}
     * @property {Object} labels - The formula of the labels of the graph.
     * @property {Array} series - The label, values, color and chart type of
     *   every series.
     */
    element: {
      type: Object,
      required: true,
    },
  },
  data() {
    return { textColor: '' }
  },
  computed: {
    chartData() {
      return getGraphChartData({
        resolve: (formula) => this.resolveFormula(formula),
        element: this.element,
        colorVariables: this.colorVariables,
        t: (key, values) => this.$t(key, values),
      })
    },
    chartOptions() {
      // The chart is drawn on a canvas, so it can't inherit the text color.
      const color = this.textColor
      return color
        ? {
            plugins: { legend: { labels: { color } } },
            scales: { x: { ticks: { color } }, y: { ticks: { color } } },
          }
        : {}
    },
  },
  mounted() {
    this.textColor = window.getComputedStyle(this.$el).color
  },
}
</script>
