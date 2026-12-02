<template>
  <FormGroup :label="label" small-label required class="margin-bottom-2">
    <template v-if="copied" #after-label>{{ $t('copied.label') }}</template>
    <FormInput
      :model-value="value"
      readonly
      class="copyable-url"
      @click="copy"
    />
  </FormGroup>
</template>

<script setup>
import { ref } from 'vue'
import { copyToClipboard } from '@baserow/modules/core/utils/clipboard'

const props = defineProps({
  label: { type: String, required: true },
  value: { type: String, required: true },
})

const copied = ref(false)

async function copy() {
  await copyToClipboard(props.value)
  copied.value = true
  setTimeout(() => {
    copied.value = false
  }, 2000)
}
</script>
