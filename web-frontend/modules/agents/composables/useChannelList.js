import { computed, onMounted, ref, watch } from 'vue'
import { useNuxtApp } from '#app'
import { notifyIf } from '@baserow/modules/core/utils/error'
import AgentChannelService from '@baserow/modules/agents/services/agentChannels'

/**
 * Reactive list of an agent's channels. It fetches them and mirrors whatever the
 * server accepted; when an update is rejected, the channel keeps the server's
 * version rather than the rejected draft.
 *
 * @param {import('vue').Ref<object>} agent Reactive reference to the agent.
 * @returns {object} The channel list, loading flags and mutating actions.
 */
export function useChannelList(agent) {
  const { $client } = useNuxtApp()
  const service = AgentChannelService($client)
  const channels = ref([])
  const loading = ref(false)
  const loadError = ref(false)
  const savingIds = ref(new Set())
  let request = 0

  const agentId = () => agent.value?.id

  async function fetchChannels() {
    if (!agentId()) return
    const current = ++request
    loading.value = true
    loadError.value = false
    try {
      const { data } = await service.list(agentId())
      if (current === request) channels.value = data
    } catch {
      if (current === request) loadError.value = true
    } finally {
      if (current === request) loading.value = false
    }
  }

  function replace(channel) {
    channels.value = channels.value.map((item) =>
      item.id === channel.id ? channel : item
    )
  }

  async function createChannel(type, values = {}) {
    try {
      const { data } = await service.create(agentId(), { type, ...values })
      channels.value = [...channels.value, data]
      return data
    } catch (error) {
      notifyIf(error, 'agent')
      return null
    }
  }

  /**
   * @param {object} channel Channel being edited.
   * @param {object} values Fields to send to the server.
   * @returns {Promise<boolean>} True when the server accepted the update.
   */
  async function updateChannel(channel, values) {
    savingIds.value = new Set(savingIds.value).add(channel.id)
    try {
      const { data } = await service.update(agentId(), channel.id, values)
      replace(data)
      return true
    } catch (error) {
      notifyIf(error, 'agent')
      return false
    } finally {
      const remaining = new Set(savingIds.value)
      remaining.delete(channel.id)
      savingIds.value = remaining
    }
  }

  async function deleteChannel(channel) {
    try {
      await service.delete(agentId(), channel.id)
      channels.value = channels.value.filter(({ id }) => id !== channel.id)
    } catch (error) {
      notifyIf(error, 'agent')
    }
  }

  onMounted(fetchChannels)
  watch(
    () => agentId(),
    () => {
      channels.value = []
      fetchChannels()
    }
  )

  return {
    channels: computed(() => channels.value),
    loading,
    loadError,
    savingIds,
    fetchChannels,
    createChannel,
    updateChannel,
    deleteChannel,
  }
}
