<template>
  <div class="aggregation-series-form">
    <FormGroup
      :label="$t('aggregationSeriesForm.aggregationFieldLabel')"
      small-label
      horizontal
      horizontal-narrow
      class="margin-bottom-1"
    >
      <Dropdown
        :model-value="series.field_id"
        :disabled="disabled"
        @update:model-value="selectField"
      >
        <DropdownItem
          v-for="field in fields"
          :key="field.id"
          :name="field.name"
          :value="field.id"
          :icon="fieldIconClass(field)"
        />
      </Dropdown>
    </FormGroup>
    <FormGroup
      v-if="series.field_id"
      :label="$t('aggregationSeriesForm.aggregationTypeLabel')"
      small-label
      horizontal
      horizontal-narrow
      class="margin-bottom-1"
    >
      <Dropdown
        :model-value="series.aggregation_type"
        :disabled="disabled"
        @update:model-value="emit('update', { aggregation_type: $event })"
      >
        <DropdownItem
          v-for="aggregation in aggregationTypes"
          :key="aggregation.getType()"
          :name="aggregation.getName()"
          :value="aggregation.getType()"
        />
      </Dropdown>
    </FormGroup>
    <FormGroup
      v-if="config"
      :label="$t('aggregationSeriesForm.chartType')"
      small-label
      horizontal
      horizontal-narrow
      class="margin-bottom-1"
    >
      <Dropdown
        :model-value="config.series_chart_type"
        @update:model-value="
          emit('update-config', { series_chart_type: $event })
        "
      >
        <DropdownItem
          v-for="chartType in chartTypes"
          :key="chartType.value"
          :name="chartType.name"
          :value="chartType.value"
        />
      </Dropdown>
    </FormGroup>
    <FormGroup
      v-if="config"
      :label="$t('aggregationSeriesForm.seriesColor')"
      small-label
      horizontal
      horizontal-narrow
      class="margin-bottom-1"
    >
      <div class="aggregation-series-form__color">
        <ColorInput
          small
          :model-value="config.series_color || undefined"
          @update:model-value="emit('update-config', { series_color: $event })"
        />
        <ButtonText
          v-if="config.series_color"
          @click="emit('update-config', { series_color: null })"
        >
          {{ $t('aggregationSeriesForm.automaticColor') }}
        </ButtonText>
      </div>
    </FormGroup>
    <ButtonText icon="iconoir-bin" @click="emit('delete')">
      {{ $t('aggregationSeriesForm.deleteSeries') }}
    </ButtonText>
    <div class="separator"></div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useNuxtApp } from '#app'
import { GROUPED_AGGREGATION_IDS } from '@baserow/modules/dashboard_charts/groupedAggregationTypes'

const props = defineProps({
  series: { type: Object, required: true },
  fields: { type: Array, required: true },
  config: { type: Object, required: false, default: undefined },
  chartTypes: { type: Array, required: true },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['update', 'update-config', 'delete'])

const { $registry } = useNuxtApp()

const selectedField = computed(() =>
  props.fields.find((field) => field.id === props.series.field_id)
)

/** The aggregations of the backend that make sense for the chosen field. */
const aggregationTypes = computed(() => {
  if (!selectedField.value) {
    return []
  }
  return $registry
    .getOrderedList('groupedAggregation')
    .filter(
      (type) =>
        GROUPED_AGGREGATION_IDS.includes(type.getType()) &&
        type.fieldIsCompatible(selectedField.value)
    )
})

const fieldIconClass = (field) => $registry.get('field', field.type).iconClass

const selectField = (fieldId) => {
  const field = props.fields.find(({ id }) => id === fieldId)
  const compatible = $registry
    .getOrderedList('groupedAggregation')
    .filter((type) => type.fieldIsCompatible(field))
  const keep = compatible.some(
    (type) => type.getType() === props.series.aggregation_type
  )
  emit('update', {
    field_id: fieldId,
    aggregation_type: keep
      ? props.series.aggregation_type
      : compatible[0]?.getType() || '',
  })
}
</script>
