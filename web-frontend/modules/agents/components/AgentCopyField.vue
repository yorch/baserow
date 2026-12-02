<template>
  <FormGroup :label="label" small-label>
    <div class="agent-copy-field">
      <input
        class="agent-copy-field__value"
        type="text"
        readonly
        :value="value"
        @focus="$event.target.select()"
      />
      <Button
        type="secondary"
        size="small"
        button-type="button"
        icon="iconoir-copy"
        @click="copy"
        >{{
          copied ? $t('agentChannels.copied') : $t('agentChannels.copy')
        }}</Button
      >
    </div>
  </FormGroup>
</template>

<script setup>
import { onBeforeUnmount, ref } from 'vue'
import { copyToClipboard } from '@baserow/modules/core/utils/clipboard'

const props = defineProps({
  label: { type: String, required: true },
  value: { type: String, required: true },
})
const copied = ref(false)
let timeout = null

async function copy() {
  try {
    await copyToClipboard(props.value)
    copied.value = true
    clearTimeout(timeout)
    timeout = setTimeout(() => (copied.value = false), 2000)
  } catch {
    copied.value = false
  }
}
onBeforeUnmount(() => clearTimeout(timeout))
</script>
