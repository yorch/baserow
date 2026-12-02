<template>
  <div class="agent-channel-card" :data-card-id="channel.id">
    <div class="agent-channel-card__header">
      <i class="agent-channel-card__icon" :class="type.icon" />
      <span class="agent-channel-card__name">{{
        type.getChannelName(channel)
      }}</span>
      <SwitchInput
        :model-value="channel.enabled"
        :disabled="!editable || saving"
        small
        :aria-label="$t('agentChannels.enabled')"
        @update:model-value="save({ enabled: $event })"
      />
      <ButtonIcon
        v-if="editable"
        icon="iconoir-bin"
        :aria-label="$t('agentChannels.delete')"
        @click="confirmDelete = true"
      />
    </div>
    <p class="agent-channel-card__description">{{ type.description }}</p>
    <component
      :is="type.formComponent"
      v-bind="type.getFormProps({ savePassword })"
      :channel="channel"
      :agent-name="agentName"
      :can-edit="editable"
      @update="save($event)"
    />
    <Alert v-if="confirmDelete" type="warning">
      {{ $t('agentChannels.deleteConfirm') }}
      <template #actions>
        <Button
          type="danger"
          size="small"
          button-type="button"
          @click="$emit('delete')"
          >{{ $t('agentChannels.delete') }}</Button
        >
        <Button
          type="secondary"
          size="small"
          button-type="button"
          @click="confirmDelete = false"
          >{{ $t('action.cancel') }}</Button
        >
      </template>
    </Alert>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#app'

const props = defineProps({
  channel: { type: Object, required: true },
  agentName: { type: String, default: '' },
  editable: Boolean,
  saving: Boolean,
  /** Saves values of the channel; resolves to whether the server accepted them. */
  save: { type: Function, required: true },
})
defineEmits(['delete'])
const { $registry } = useNuxtApp()
const confirmDelete = ref(false)
const type = computed(() =>
  $registry.get('agentChannelType', props.channel.type)
)

/** Saves the password of the channel and rejects when the server refused it. */
const savePassword = async (password) => {
  if (!(await props.save({ password }))) throw new Error('password not saved')
}
</script>
