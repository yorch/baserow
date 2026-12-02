<template>
  <FormSection class="margin-bottom-2">
    <FormGroup
      :label="$t('aggregationGroupByForm.groupByFieldLabel')"
      small-label
      horizontal
      horizontal-narrow
      class="margin-bottom-1"
    >
      <Dropdown
        :model-value="selected"
        :disabled="disabled"
        @update:model-value="select"
      >
        <DropdownItem
          :name="$t('aggregationGroupByForm.groupByNone')"
          :value="NONE"
        />
        <DropdownItem
          :name="$t('aggregationGroupByForm.groupByRowId')"
          :value="ROW_ID"
        />
        <DropdownItem
          v-for="field in groupableFields"
          :key="field.id"
          :name="field.name"
          :value="field.id"
          :icon="$registry.get('field', field.type).iconClass"
        />
      </Dropdown>
    </FormGroup>
    <FormGroup
      v-if="isMultiValued"
      :label="$t('aggregationGroupByForm.modeLabel')"
      small-label
      horizontal
      horizontal-narrow
      class="margin-bottom-1"
    >
      <Dropdown
        :model-value="groupBy.mode || 'complete'"
        @update:model-value="emit('update', { ...groupBy, mode: $event })"
      >
        <DropdownItem
          :name="$t('aggregationGroupByForm.completeSelection')"
          value="complete"
        />
        <DropdownItem
          :name="$t('aggregationGroupByForm.eachOption')"
          value="individual"
        />
      </Dropdown>
    </FormGroup>
    <FormGroup
      :label="$t('aggregationGroupByForm.bucketLimit')"
      :helper-text="$t('aggregationGroupByForm.bucketLimitHelp')"
      small-label
      horizontal
      horizontal-narrow
    >
      <FormInput
        type="number"
        :model-value="bucketLimit === null ? '' : String(bucketLimit)"
        @update:model-value="updateBucketLimit"
      />
    </FormGroup>
  </FormSection>
</template>

<script setup>
import { computed } from 'vue'
import { useNuxtApp } from '#app'

const NONE = 'none'
const ROW_ID = 'row_id'
const MULTI_VALUED_TYPES = [
  'multiple_select',
  'link_row',
  'multiple_collaborators',
]

const props = defineProps({
  groupBy: { type: Object, default: null },
  fields: { type: Array, required: true },
  bucketLimit: { type: Number, default: null },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['update', 'update-bucket-limit'])

const { $registry } = useNuxtApp()

const groupableFields = computed(() =>
  props.fields.filter((field) => {
    const fieldType = $registry.get('field', field.type)
    return fieldType.getCanGroupByInView?.(field) !== false
  })
)

const selected = computed(() => {
  if (!props.groupBy) {
    return NONE
  }
  return props.groupBy.field_id === null ? ROW_ID : props.groupBy.field_id
})

const isMultiValued = computed(() => {
  const field = props.fields.find(({ id }) => id === props.groupBy?.field_id)
  return Boolean(field && MULTI_VALUED_TYPES.includes(field.type))
})

const select = (value) => {
  if (value === NONE) {
    emit('update', null)
  } else if (value === ROW_ID) {
    emit('update', { field_id: null, mode: 'complete' })
  } else {
    emit('update', { field_id: value, mode: 'complete' })
  }
}

const updateBucketLimit = (value) => {
  const number = parseInt(value, 10)
  emit('update-bucket-limit', Number.isNaN(number) ? null : number)
}
</script>
