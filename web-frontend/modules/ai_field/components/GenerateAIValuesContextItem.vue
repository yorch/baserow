<template>
  <div v-if="field.type === 'ai' && canGenerate">
    <a class="context__menu-item-link" @click="open">
      <i class="context__menu-item-icon iconoir-sparks"></i>
      {{ $t('generateAIValuesContextItem.generate') }}
    </a>
    <GenerateAIValuesModal ref="modal" :field="field" :view="view" />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#app'
import GenerateAIValuesModal from '@baserow/modules/ai_field/components/GenerateAIValuesModal'
import { canGenerateAIFieldValues } from '@baserow/modules/ai_field/utils/aiField'

const props = defineProps({
  field: { type: Object, required: true },
  view: { type: Object, required: false, default: null },
  table: { type: Object, required: false, default: null },
  database: { type: Object, required: false, default: null },
})
defineEmits(['hide-context'])

const { $hasPermission, $registry } = useNuxtApp()

const canGenerate = computed(() =>
  canGenerateAIFieldValues(
    { $hasPermission, $registry },
    props.field,
    props.table || { id: props.field.table_id },
    props.database?.workspace?.id ?? null
  )
)

const modal = ref(null)

function open() {
  modal.value?.show()
}
</script>
