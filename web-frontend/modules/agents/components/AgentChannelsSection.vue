<template>
  <section class="agent-channels" :aria-busy="loading">
    <div class="agent-channels__header">
      <h3 class="agent-channels__title">{{ $t('agentChannels.title') }}</h3>
      <div
        v-if="editable && !loading && !loadError"
        class="agent-channels__add"
      >
        <ButtonText
          v-for="type in channelTypes"
          :key="type.type"
          type="primary"
          size="small"
          button-type="button"
          :icon="'iconoir-plus'"
          :disabled="creating"
          @click="add(type.type)"
        >
          {{ $t('agentChannels.add', { type: type.name }) }}
        </ButtonText>
      </div>
    </div>
    <div v-if="loading" class="skeleton" aria-hidden="true">
      <SkeletonBlock width="100%" height="120px" />
    </div>
    <Alert v-else-if="loadError" type="error">
      {{ $t('agentChannels.loadError') }}
      <template #actions>
        <Button
          type="secondary"
          size="small"
          button-type="button"
          @click="fetchChannels"
          >{{ $t('agentChannels.retry') }}</Button
        >
      </template>
    </Alert>
    <p v-else-if="!channels.length" class="agent-channels__empty">
      {{ $t('agentChannels.empty') }}
    </p>
    <div v-else class="agent-channels__list">
      <AgentChannelCard
        v-for="channel in channels"
        :key="channel.id"
        :channel="channel"
        :agent-name="agent?.name || ''"
        :editable="editable"
        :saving="savingIds.has(channel.id)"
        :save="(values) => updateChannel(channel, values)"
        @delete="deleteChannel(channel)"
      />
    </div>
  </section>
</template>

<script setup>
import { computed, inject, ref } from 'vue'
import { useNuxtApp } from '#app'
import ButtonText from '@baserow/modules/core/components/ButtonText'
import AgentChannelCard from '@baserow/modules/agents/components/AgentChannelCard'
import { useChannelList } from '@baserow/modules/agents/composables/useChannelList'

defineOptions({ inheritAttrs: false })
defineProps({
  /** True when the current user is allowed to manage the channels. */
  editable: Boolean,
})
const { $registry } = useNuxtApp()
const agent = inject('agentApplication')
const creating = ref(false)
const {
  channels,
  loading,
  loadError,
  savingIds,
  fetchChannels,
  createChannel,
  updateChannel,
  deleteChannel,
} = useChannelList(agent)

const channelTypes = computed(() =>
  $registry
    .getOrderedList('agentChannelType')
    .filter((type) => type.formComponent)
)

async function add(type) {
  if (creating.value) return
  creating.value = true
  try {
    await createChannel(type)
  } finally {
    creating.value = false
  }
}
</script>
