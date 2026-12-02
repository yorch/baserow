<template>
  <div class="agent-channel-form">
    <AgentCopyField :label="$t('agentChannels.embedCode')" :value="embedCode" />
    <AgentChannelAppearance
      :channel="channel"
      :agent-name="agentName"
      :can-edit="canEdit"
      @update="$emit('update', $event)"
    />
    <FormGroup :label="$t('agentChannels.buttonText')" small-label>
      <FormInput
        v-model="buttonText"
        :maxlength="60"
        :disabled="!canEdit"
        @blur="commitButtonText"
      />
    </FormGroup>
    <FormGroup :label="$t('agentChannels.buttonPosition')" small-label>
      <Dropdown
        :model-value="channel.button_position"
        :disabled="!canEdit"
        @update:model-value="$emit('update', { button_position: $event })"
      >
        <DropdownItem
          v-for="position in BUTTON_POSITIONS"
          :key="position"
          :name="$t(`agentChannels.position_${position}`)"
          :value="position"
        />
      </Dropdown>
    </FormGroup>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useNuxtApp } from '#app'
import AgentChannelAppearance from '@baserow/modules/agents/components/AgentChannelAppearance'
import AgentCopyField from '@baserow/modules/agents/components/AgentCopyField'
import { BUTTON_POSITIONS } from '@baserow/modules/agents/constants'
import { getEmbedCode } from '@baserow/modules/agents/utils/channels'

const props = defineProps({
  channel: { type: Object, required: true },
  agentName: { type: String, default: '' },
  canEdit: Boolean,
})
const emit = defineEmits(['update'])
const { $config } = useNuxtApp()
const buttonText = ref(props.channel.button_text ?? '')
const embedCode = computed(() =>
  getEmbedCode($config.public.publicBackendUrl, props.channel.slug)
)

watch(
  () => props.channel.button_text,
  (value) => (buttonText.value = value ?? '')
)

function commitButtonText() {
  if (buttonText.value === (props.channel.button_text ?? '')) return
  emit('update', { button_text: buttonText.value })
}
</script>
