<template>
  <ChooseSingleSelectField
    :value="options.field_id"
    :table="table"
    :database="database"
    :view="view"
    :fields="fields"
    :read-only="readOnly"
    @input="emit('update', { field_id: $event })"
  >
    <div class="control__label">
      {{ $t('singleSelectColorValueProviderForm.chooseAColor') }}
    </div>
  </ChooseSingleSelectField>
</template>

<script setup>
import ChooseSingleSelectField from '@baserow/modules/database/components/field/ChooseSingleSelectField'

defineProps({
  options: { type: Object, required: true },
  database: { type: Object, required: true },
  view: { type: Object, required: true },
  table: { type: Object, required: true },
  fields: { type: Array, required: true },
  readOnly: { type: Boolean, required: true },
})

const emit = defineEmits(['update'])
</script>
