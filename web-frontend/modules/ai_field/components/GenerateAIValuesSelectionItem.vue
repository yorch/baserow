<template>
  <li class="context__menu-item">
    <a
      class="context__menu-item-link"
      :class="{ 'context__menu-item-link--loading': running }"
      @click="generate"
    >
      <i class="context__menu-item-icon iconoir-sparks"></i>
      {{ $t('generateAIValuesSelectionItem.generate') }}
    </a>
  </li>
</template>

<script setup>
import { useGenerateAIValues } from '@baserow/modules/ai_field/composables/useGenerateAIValues'

const props = defineProps({
  field: { type: Object, required: true },
  getRows: { type: Function, required: true },
  storePrefix: { type: String, required: false, default: '' },
  database: { type: Object, required: false, default: null },
})
const emit = defineEmits(['click'])

const { running, generateForRows } = useGenerateAIValues(() => props.field)

async function generate() {
  if (running.value) {
    return
  }
  const rows = await props.getRows()
  const rowIds = rows.map((row) => row.id).filter((id) => id > 0)
  emit('click')
  if (rowIds.length > 0) {
    await generateForRows(rowIds)
  }
}
</script>
