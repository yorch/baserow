<template>
  <div class="chart-widget">
    <div
      v-if="dataSource && !loading"
      class="chart-widget__chart"
      :class="{ 'chart-widget__chart--hidden': !rendered }"
    >
      <Chart :data="chartData" @rendered="rendered = true" />
    </div>
    <div
      v-if="!rendered && !loading && chartData.datasets.length"
      class="chart-widget__loading"
    >
      <div class="loading"></div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#app'
import Chart from '@baserow/modules/dashboard_charts/components/Chart'
import { getDashboardChartData } from '@baserow/modules/dashboard_charts/dashboard/chartData'

const props = defineProps({
  widget: { type: Object, required: true },
  storePrefix: { type: String, required: false, default: '' },
  loading: { type: Boolean, required: false, default: false },
})

const { $store, $registry, $i18n } = useNuxtApp()
const rendered = ref(false)

const dataSource = computed(() =>
  $store.getters[`${props.storePrefix}dashboardApplication/getDataSourceById`](
    props.widget.data_source_id
  )
)
const dataSourceData = computed(() =>
  $store.getters[
    `${props.storePrefix}dashboardApplication/getDataForDataSource`
  ](dataSource.value?.id)
)

const chartData = computed(() =>
  getDashboardChartData({
    dataSource: dataSource.value,
    dataSourceData: dataSourceData.value,
    seriesConfig: props.widget.series_config || [],
    defaultType: props.widget.default_series_chart_type,
    $registry,
    $t: (key) => $i18n.t(key),
  })
)
</script>
