<template>
  <ChartWidgetSettingsBase
    ref="base"
    v-bind="$props"
    :chart-types="chartTypes"
  />
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#app'
import ChartWidgetSettingsBase from '@baserow/modules/dashboard_charts/components/widget/ChartWidgetSettingsBase'

defineProps({
  linkFilterWidgetId: { type: Number, default: null },
  showOwnFilters: { type: Boolean, default: true },
  small: { type: Boolean, default: true },
  dashboard: { type: Object, required: true },
  widget: { type: Object, required: true },
  storePrefix: { type: String, required: false, default: '' },
})

const { $i18n } = useNuxtApp()
const base = ref(null)

const chartTypes = computed(() => [
  { value: 'Pie', name: $i18n.t('aggregationSeriesForm.pieChart') },
  { value: 'Doughnut', name: $i18n.t('aggregationSeriesForm.doughnutChart') },
])

defineExpose({ validate: () => base.value.validate() })
</script>
