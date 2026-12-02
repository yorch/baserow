<template>
  <div class="formula-field-ai">
    <a class="formula-field-ai__link" href="#" @click.prevent.stop="open">
      <i class="iconoir-sparks"></i>
      {{ $t('formulaFieldAI.generateWithAI') }}
    </a>
    <AIFormulaModal
      ref="modal"
      :database="database"
      :table="table"
      @update-formula="$emit('update-formula', $event)"
    />
  </div>
</template>

<script setup>
import { ref } from 'vue'
import AIFormulaModal from '@baserow/modules/ai_field/components/AIFormulaModal'

defineProps({
  database: { type: Object, required: true },
  table: { type: Object, required: true },
})
defineEmits(['update-formula'])

const modal = ref(null)

function open() {
  modal.value?.show()
}
</script>
