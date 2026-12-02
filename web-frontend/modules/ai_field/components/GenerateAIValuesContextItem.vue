<template>
  <div v-if="field.type === 'ai'">
    <a class="context__menu-item-link" @click="open">
      <i class="context__menu-item-icon iconoir-sparks"></i>
      {{ $t('generateAIValuesContextItem.generate') }}
    </a>
    <GenerateAIValuesModal ref="modal" :field="field" :view="view" />
  </div>
</template>

<script setup>
import { ref } from 'vue'
import GenerateAIValuesModal from '@baserow/modules/ai_field/components/GenerateAIValuesModal'

defineProps({
  field: { type: Object, required: true },
  view: { type: Object, required: false, default: null },
  table: { type: Object, required: false, default: null },
  database: { type: Object, required: false, default: null },
})
defineEmits(['hide-context'])

const modal = ref(null)

function open() {
  modal.value?.show()
}
</script>
