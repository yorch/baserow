<template>
  <div class="row-edit-field-ai">
    <component
      :is="outputComponent"
      ref="output"
      v-bind="$attrs"
      :workspace-id="workspaceId"
      :field="field"
      :value="value"
      :row="row"
      :all-fields-in-table="allFieldsInTable"
      :read-only="readOnly"
      :required="required"
      :touched="touched"
      :row-is-created="rowIsCreated"
    />
    <div v-if="canGenerate" class="row-edit-field-ai__actions">
      <Button
        type="secondary"
        size="small"
        icon="iconoir-sparks"
        :loading="running"
        :disabled="running || !!field.error"
        @click="generate"
      >
        {{ $t('rowEditFieldAI.generate') }}
      </Button>
      <span v-if="field.error" class="row-edit-field-ai__error">
        {{ field.error }}
      </span>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#app'
import { useGenerateAIValues } from '@baserow/modules/ai_field/composables/useGenerateAIValues'

defineOptions({ inheritAttrs: false })

const props = defineProps({
  workspaceId: { type: Number, required: false, default: null },
  field: { type: Object, required: true },
  value: {
    type: [String, Number, Object, Boolean, Array],
    required: false,
    default: undefined,
  },
  row: { type: Object, required: false, default: null },
  allFieldsInTable: { type: Array, required: false, default: null },
  readOnly: { type: Boolean, required: false, default: false },
  required: { type: Boolean, required: false, default: false },
  touched: { type: Boolean, required: false, default: true },
  rowIsCreated: { type: Boolean, required: false, default: true },
})

const { $registry } = useNuxtApp()
const output = ref(null)

const { running, generateForRows } = useGenerateAIValues(() => props.field)

const outputComponent = computed(() => {
  const fieldType = $registry.get('field', props.field.type)
  return fieldType
    .getOutputFieldType(props.field)
    .getRowEditFieldComponent(props.field)
})

// A row that isn't saved yet has nothing to generate a value for.
const canGenerate = computed(
  () => !props.readOnly && props.row?.id > 0 && props.rowIsCreated
)

function generate() {
  return generateForRows([props.row.id])
}

function isValid() {
  return output.value?.isValid?.() ?? true
}

defineExpose({ isValid })
</script>
