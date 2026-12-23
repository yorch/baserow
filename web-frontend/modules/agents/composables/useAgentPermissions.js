import { onMounted, ref, watch } from 'vue'
import { useNuxtApp } from '#app'
import { notifyIf } from '@baserow/modules/core/utils/error'
import AgentPermissionService from '@baserow/modules/agents/services/agentPermissions'
import { API_ERROR_CODE } from '@baserow/modules/agents/constants'
import { withAllCapabilities } from '@baserow/modules/agents/utils/agentPermissions'

/**
 * The participation rules of one agent: who may chat with it, approve its tool
 * calls and continue the conversations its triggers started.
 *
 * @param {import('vue').Ref<object>} agent The agent whose rules are shown.
 * @returns {object} The rules by capability, their state and the actions.
 */
export function useAgentPermissions(agent) {
  const { $client } = useNuxtApp()
  const service = AgentPermissionService($client)
  const rules = ref(withAllCapabilities(null))
  const loading = ref(false)
  const loadError = ref(false)
  const savingCapability = ref(null)
  const errors = ref({})
  let request = 0

  async function fetchRules() {
    if (!agent.value?.id) return
    const current = ++request
    loading.value = true
    loadError.value = false
    try {
      const { data } = await service.get(agent.value.id)
      if (current === request) rules.value = withAllCapabilities(data)
    } catch {
      if (current === request) loadError.value = true
    } finally {
      if (current === request) loading.value = false
    }
  }

  /**
   * Saves the rule of a capability and shows what the server holds afterwards.
   *
   * @param {string} capability `chat`, `approve` or `continue`.
   * @param {string} role The role to give.
   * @param {Array} subjects The people a custom rule names.
   * @returns {Promise<boolean>} Whether the server accepted the rule.
   */
  async function saveRule(capability, role, subjects) {
    savingCapability.value = capability
    errors.value = { ...errors.value, [capability]: '' }
    try {
      const { data } = await service.update(
        agent.value.id,
        capability,
        role,
        subjects.map(({ subject_type, subject_id }) => ({
          subject_type,
          subject_id,
        }))
      )
      // The endpoint answers the rule it saved, not every rule.
      rules.value = withAllCapabilities({ ...rules.value, [capability]: data })
      return true
    } catch (error) {
      if (
        error.response?.data?.error === API_ERROR_CODE.RULE_LEAVES_NO_APPROVER
      ) {
        errors.value = { ...errors.value, [capability]: 'noApprover' }
      } else {
        notifyIf(error, 'agent')
      }
      return false
    } finally {
      savingCapability.value = null
    }
  }

  function searchPeople(search, excludeUserIds) {
    return service.options(agent.value.id, { search, excludeUserIds })
  }

  onMounted(fetchRules)
  watch(() => agent.value?.id, fetchRules)

  return {
    rules,
    loading,
    loadError,
    savingCapability,
    errors,
    fetchRules,
    saveRule,
    searchPeople,
  }
}
