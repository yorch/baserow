<template>
  <FormSection class="margin-bottom-2">
    <FormGroup
      :label="$t('aggregationSortByForm.sortByFieldLabel')"
      small-label
      horizontal
      horizontal-narrow
      class="margin-bottom-1"
    >
      <Dropdown :model-value="selected" @update:model-value="select">
        <DropdownItem :name="$t('aggregationSortByForm.none')" :value="NONE" />
        <DropdownItem
          v-for="option in options"
          :key="option.reference"
          :name="option.name"
          :value="option.reference"
        />
      </Dropdown>
    </FormGroup>
    <FormGroup v-if="sort" small-label horizontal horizontal-narrow>
      <Dropdown
        :model-value="sort.direction || 'ASC'"
        @update:model-value="emit('update', { ...sort, direction: $event })"
      >
        <DropdownItem
          :name="$t('aggregationSortByForm.ascending')"
          value="ASC"
        />
        <DropdownItem
          :name="$t('aggregationSortByForm.descending')"
          value="DESC"
        />
      </Dropdown>
    </FormGroup>
  </FormSection>
</template>

<script setup>
import { computed } from 'vue'
import { useNuxtApp } from '#app'

const NONE = 'none'

const props = defineProps({
  sort: { type: Object, default: null },
  series: { type: Array, required: true },
  groupBy: { type: Object, default: null },
  fields: { type: Array, required: true },
})
const emit = defineEmits(['update'])

const { $registry } = useNuxtApp()

const fieldName = (fieldId) =>
  props.fields.find(({ id }) => id === fieldId)?.name || `#${fieldId}`

/** The series and the group by that can be sorted on. */
const options = computed(() => {
  const result = props.series
    .filter((item) => item.field_id && item.aggregation_type)
    .map((item) => {
      const aggregation = $registry.exists(
        'groupedAggregation',
        item.aggregation_type
      )
        ? $registry.get('groupedAggregation', item.aggregation_type).getName()
        : item.aggregation_type
      return {
        sortOn: 'SERIES',
        reference: `field_${item.field_id}_${item.aggregation_type}`,
        name: `${fieldName(item.field_id)} (${aggregation})`,
      }
    })
  if (props.groupBy && props.groupBy.field_id !== null) {
    result.unshift({
      sortOn: 'GROUP_BY',
      reference: `field_${props.groupBy.field_id}`,
      name: fieldName(props.groupBy.field_id),
    })
  }
  return result
})

const selected = computed(() => {
  const reference = props.sort?.reference
  return options.value.some((option) => option.reference === reference)
    ? reference
    : NONE
})

const select = (reference) => {
  const option = options.value.find((item) => item.reference === reference)
  emit(
    'update',
    option
      ? {
          sort_on: option.sortOn,
          reference: option.reference,
          direction: props.sort?.direction || 'ASC',
        }
      : null
  )
}
</script>
