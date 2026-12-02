<template>
  <div class="agent-channel-appearance">
    <FormGroup :label="$t('agentChannels.titleLabel')" small-label>
      <FormInput
        v-model="draft.title"
        :placeholder="agentName"
        :maxlength="160"
        :disabled="!canEdit"
        @blur="commit('title')"
      />
    </FormGroup>
    <FormGroup :label="$t('agentChannels.welcomeText')" small-label>
      <FormTextarea
        v-model="draft.welcome_text"
        :rows="3"
        :maxlength="2000"
        :disabled="!canEdit"
        @blur="commit('welcome_text')"
      />
    </FormGroup>
    <FormGroup
      :label="$t('agentChannels.accentColor')"
      :error="!isColorValid(draft.accent_color)"
      :error-message="$t('agentChannels.invalidColor')"
      small-label
    >
      <FormInput
        v-model="draft.accent_color"
        placeholder="#5190ef"
        :disabled="!canEdit"
        :error="!isColorValid(draft.accent_color)"
        @blur="commit('accent_color')"
      />
    </FormGroup>
  </div>
</template>

<script setup>
import { reactive, watch } from 'vue'
import FormTextarea from '@baserow/modules/core/components/FormTextarea'
import { isColorValid } from '@baserow/modules/agents/utils/channels'

const props = defineProps({
  channel: { type: Object, required: true },
  agentName: { type: String, default: '' },
  canEdit: Boolean,
})
const emit = defineEmits(['update'])
const FIELDS = ['title', 'welcome_text', 'accent_color']
const read = () =>
  Object.fromEntries(FIELDS.map((f) => [f, props.channel[f] ?? '']))
const draft = reactive(read())

watch(
  () => FIELDS.map((field) => props.channel[field]),
  () => Object.assign(draft, read())
)

/** Saves a field once the member leaves it, when it is valid and changed. */
function commit(field) {
  if (field === 'accent_color' && !isColorValid(draft[field])) return
  if (draft[field] === (props.channel[field] ?? '')) return
  emit('update', { [field]: draft[field] })
}
</script>
