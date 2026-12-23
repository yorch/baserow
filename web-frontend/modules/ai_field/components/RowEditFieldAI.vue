<template>
  <div class="row-edit-field-ai">
    <component :is="outputComponent" ref="output" v-bind="forwarded" />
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
import { computed, ref, useAttrs } from 'vue'
import { useNuxtApp } from '#app'
import { useGenerateAIValues } from '@baserow/modules/ai_field/composables/useGenerateAIValues'
import { canGenerateAIFieldValues } from '@baserow/modules/ai_field/utils/aiField'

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

const { $registry, $hasPermission } = useNuxtApp()
const output = ref(null)
const attrs = useAttrs()

const { running, generateForRows } = useGenerateAIValues(() => props.field)

const outputComponent = computed(() => {
  const fieldType = $registry.get('field', props.field.type)
  return fieldType
    .getOutputFieldType(props.field)
    .getRowEditFieldComponent(props.field)
})

/**
 * Generated markdown mentions an id, it doesn't point at a real user, and an
 * image URL in it isn't one of the files of the field.
 */
const isRichText = computed(
  () =>
    (props.field.ai_output_type || 'text') === 'text' &&
    props.field.long_text_enable_rich_text === true
)

const forwarded = computed(() => ({
  ...attrs,
  workspaceId: props.workspaceId,
  field: props.field,
  value: props.value,
  row: props.row,
  allFieldsInTable: props.allFieldsInTable,
  readOnly: props.readOnly,
  required: props.required,
  touched: props.touched,
  rowIsCreated: props.rowIsCreated,
  ...(isRichText.value ? { enableMentions: false, enableImages: false } : {}),
}))

// A row that isn't saved yet has nothing to generate a value for.
const canGenerate = computed(
  () =>
    !props.readOnly &&
    props.row?.id > 0 &&
    props.rowIsCreated &&
    canGenerateAIFieldValues(
      { $hasPermission, $registry },
      props.field,
      { id: props.field.table_id },
      props.workspaceId
    )
)

function generate() {
  return generateForRows([props.row.id])
}

function isValid() {
  return output.value?.isValid?.() ?? true
}

defineExpose({ isValid })
</script>
