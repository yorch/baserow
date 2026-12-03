<template>
  <div
    class="grid-view-field-ai"
    :class="{ 'grid-view-field-ai--pending': running }"
  >
    <component
      :is="outputComponent"
      v-bind="delegatedProps"
      class="active"
      @editing-changed="onEditingChanged"
    />
    <div v-if="showAction" class="grid-view-field-ai__actions">
      <Button
        type="secondary"
        size="tiny"
        icon="iconoir-sparks"
        :loading="running"
        :disabled="!canGenerate"
        @mousedown.stop
        @click.stop="generate"
      >
        {{ $t(label) }}
      </Button>
      <span v-if="field.error" class="grid-view-field-ai__error">
        {{ field.error }}
      </span>
    </div>
  </div>
</template>

<script setup>
import { useAIFieldGridCell } from '@baserow/modules/ai_field/composables/useAIFieldGridCell'

defineOptions({ inheritAttrs: false })

const props = defineProps({
  workspaceId: { type: Number, required: false, default: null },
  field: { type: Object, required: true },
  value: {
    type: [String, Number, Object, Boolean, Array],
    required: false,
    default: null,
  },
  row: { type: Object, required: false, default: null },
  readOnly: { type: Boolean, required: false, default: false },
  storePrefix: { type: String, required: false, default: '' },
})

const {
  outputComponent,
  delegatedProps,
  canGenerate,
  showAction,
  running,
  label,
  generate,
  onEditingChanged,
} = useAIFieldGridCell(props, (outputFieldType) =>
  outputFieldType.getGridViewFieldComponent(props.field)
)
</script>
