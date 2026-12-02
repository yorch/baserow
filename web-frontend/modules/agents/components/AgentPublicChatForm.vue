<template>
  <div class="agent-channel-form">
    <AgentCopyField :label="$t('agentChannels.link')" :value="link" />
    <AgentChannelAppearance
      :channel="channel"
      :agent-name="agentName"
      :can-edit="canEdit"
      @update="$emit('update', $event)"
    />
    <FormGroup :label="$t('agentChannels.background')" small-label>
      <Dropdown
        :model-value="channel.background"
        :disabled="!canEdit"
        @update:model-value="$emit('update', { background: $event })"
      >
        <DropdownItem
          v-for="background in BACKGROUNDS"
          :key="background"
          :name="$t(`agentChannels.background_${background}`)"
          :value="background"
        />
      </Dropdown>
    </FormGroup>
    <FormGroup
      :label="$t('agentChannels.backgroundColor')"
      :error="!isColorValid(backgroundColor)"
      :error-message="$t('agentChannels.invalidColor')"
      small-label
    >
      <FormInput
        v-model="backgroundColor"
        placeholder="#ffffff"
        :disabled="!canEdit"
        :error="!isColorValid(backgroundColor)"
        @blur="commitBackgroundColor"
      />
    </FormGroup>
    <FormGroup
      :label="$t('agentChannels.password')"
      :error="!!passwordError"
      :error-message="passwordError"
      small-label
    >
      <p class="agent-channel-form__hint">
        {{
          channel.has_password
            ? $t('agentChannels.passwordSet')
            : $t('agentChannels.passwordNotSet')
        }}
      </p>
      <div v-if="canEdit" class="agent-channel-form__password">
        <FormInput
          v-model="password"
          type="password"
          autocomplete="new-password"
          :placeholder="$t('agentChannels.newPassword')"
          :error="!!passwordError"
        />
        <Button
          type="secondary"
          size="small"
          button-type="button"
          :disabled="!password"
          :loading="savingPassword"
          @click="setPassword"
          >{{ $t('agentChannels.savePassword') }}</Button
        >
        <Button
          v-if="channel.has_password"
          type="secondary"
          size="small"
          button-type="button"
          :loading="savingPassword"
          @click="removePassword"
          >{{ $t('agentChannels.removePassword') }}</Button
        >
      </div>
    </FormGroup>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useNuxtApp } from '#app'
import { useI18n } from 'vue-i18n'
import AgentChannelAppearance from '@baserow/modules/agents/components/AgentChannelAppearance'
import AgentCopyField from '@baserow/modules/agents/components/AgentCopyField'
import {
  BACKGROUNDS,
  PASSWORD_MIN_LENGTH,
} from '@baserow/modules/agents/constants'
import {
  getPublicChatLink,
  isColorValid,
  isPasswordValid,
} from '@baserow/modules/agents/utils/channels'

const props = defineProps({
  channel: { type: Object, required: true },
  agentName: { type: String, default: '' },
  canEdit: Boolean,
  /** Saves the password; rejects when the server refused it. */
  savePassword: { type: Function, required: true },
})
const emit = defineEmits(['update'])
const { $config } = useNuxtApp()
const { t } = useI18n()
const backgroundColor = ref(props.channel.background_color ?? '')
const password = ref('')
const passwordError = ref('')
const savingPassword = ref(false)
const link = computed(() =>
  getPublicChatLink($config.public.publicWebFrontendUrl, props.channel.slug)
)

watch(
  () => props.channel.background_color,
  (value) => (backgroundColor.value = value ?? '')
)

function commitBackgroundColor() {
  if (!isColorValid(backgroundColor.value)) return
  if (backgroundColor.value === (props.channel.background_color ?? '')) return
  emit('update', { background_color: backgroundColor.value })
}

async function save(value) {
  savingPassword.value = true
  passwordError.value = ''
  try {
    await props.savePassword(value)
    password.value = ''
  } catch {
    passwordError.value = t('agentChannels.passwordNotSaved')
  } finally {
    savingPassword.value = false
  }
}

function setPassword() {
  if (!isPasswordValid(password.value, PASSWORD_MIN_LENGTH)) {
    passwordError.value = t('agentChannels.passwordTooShort', {
      min: PASSWORD_MIN_LENGTH,
    })
    return
  }
  save(password.value)
}

const removePassword = () => save('')
</script>
