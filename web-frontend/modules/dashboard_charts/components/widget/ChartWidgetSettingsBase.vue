<template>
  <div>
    <FormGroup
      class="margin-bottom-2"
      small-label
      horizontal
      horizontal-narrow
      :label="$t('aggregationSeriesForm.chartType')"
    >
      <Dropdown
        :model-value="widget.default_series_chart_type"
        @update:model-value="changeDefaultChartType"
      >
        <DropdownItem
          v-for="chartType in chartTypes"
          :key="chartType.value"
          :name="chartType.name"
          :value="chartType.value"
        />
      </Dropdown>
    </FormGroup>
    <GroupedAggregateRowsDataSourceForm
      v-if="dataSource"
      ref="dataSourceForm"
      :dashboard="dashboard"
      :widget="widget"
      :data-source="dataSource"
      :default-values="dataSource"
      :store-prefix="storePrefix"
      :small="small"
      :show-own-filters="showOwnFilters"
      :chart-types="chartTypes"
      @values-changed="onDataSourceValuesChanged"
      @series-config-changed="onSeriesConfigChanged"
    />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#app'
import { notifyIf } from '@baserow/modules/core/utils/error'
import GroupedAggregateRowsDataSourceForm from '@baserow/modules/dashboard_charts/components/data_source/GroupedAggregateRowsDataSourceForm'

const props = defineProps({
  linkFilterWidgetId: { type: Number, default: null },
  showOwnFilters: { type: Boolean, default: true },
  small: { type: Boolean, default: true },
  dashboard: { type: Object, required: true },
  widget: { type: Object, required: true },
  storePrefix: { type: String, required: false, default: '' },
  /** The chart types a series of the widget can have: `{ value, name }`. */
  chartTypes: { type: Array, required: true },
})

const { $store } = useNuxtApp()
const dataSourceForm = ref(null)

const dataSource = computed(() =>
  $store.getters[`${props.storePrefix}dashboardApplication/getDataSourceById`](
    props.widget.data_source_id
  )
)

/** Validates the data settings before the guided widget creation completes. */
const validate = () => {
  const form = dataSourceForm.value
  if (!form) {
    return false
  }
  form.touch(true)
  const valid = form.isFormValid(true)
  if (!valid) {
    form.focusOnFirstError()
  }
  return valid
}
defineExpose({ validate })

const updateWidget = async (values, originalValues) => {
  try {
    await $store.dispatch(
      `${props.storePrefix}dashboardApplication/updateWidget`,
      {
        widgetId: props.widget.id,
        values,
        originalValues,
      }
    )
  } catch (error) {
    notifyIf(error, 'dashboard')
  }
}

const onDataSourceValuesChanged = async (changedValues) => {
  if (!dataSourceForm.value.isFormValid()) {
    return
  }
  try {
    await $store.dispatch(
      `${props.storePrefix}dashboardApplication/updateDataSource`,
      {
        dataSourceId: dataSource.value.id,
        values: changedValues,
        widget: props.widget,
        ...(props.linkFilterWidgetId == null
          ? {}
          : { linkFilterWidgetId: props.linkFilterWidgetId }),
      }
    )
  } catch (error) {
    dataSourceForm.value.reset()
    dataSourceForm.value.touch()
    notifyIf(error, 'dashboard')
  }
}

/** Changes the style of one series, the other ones keep theirs. */
const onSeriesConfigChanged = (series, changes) => {
  const current = props.widget.series_config || []
  const seriesConfig = current.map((config) =>
    config.series_id === series.id ? { ...config, ...changes } : config
  )
  updateWidget({ series_config: seriesConfig }, { series_config: current })
}

/** A new chart type of the widget restyles every series. */
const changeDefaultChartType = (chartType) => {
  const current = props.widget.series_config || []
  updateWidget(
    {
      default_series_chart_type: chartType,
      series_config: current.map((config) => ({
        ...config,
        series_chart_type: chartType,
      })),
    },
    {
      default_series_chart_type: props.widget.default_series_chart_type,
      series_config: current,
    }
  )
}
</script>
