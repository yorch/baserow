<template>
  <section class="agent-permissions" :aria-busy="loading">
    <h3 class="agent-permissions__title">{{ $t('agentPermissions.title') }}</h3>
    <div v-if="loading" class="skeleton" aria-hidden="true">
      <SkeletonBlock width="100%" height="120px" />
    </div>
    <Alert v-else-if="loadError" type="error">
      {{ $t('agentPermissions.loadError') }}
      <template #actions>
        <Button
          type="secondary"
          size="small"
          button-type="button"
          @click="fetchRules"
          >{{ $t('agentPermissions.retry') }}</Button
        >
      </template>
    </Alert>
    <template v-else>
      <AgentPermissionRule
        v-for="capability in CAPABILITIES"
        :key="capability"
        :capability="capability"
        :rule="rules[capability]"
        :editable="editable"
        :saving="savingCapability === capability"
        :error="errors[capability]"
        :search-people="searchPeople"
        @save="({ role, subjects }) => saveRule(capability, role, subjects)"
      />
    </template>
  </section>
</template>

<script setup>
import { inject } from 'vue'
import AgentPermissionRule from '@baserow/modules/agents/components/AgentPermissionRule'
import { CAPABILITIES } from '@baserow/modules/agents/constants'
import { useAgentPermissions } from '@baserow/modules/agents/composables/useAgentPermissions'

defineOptions({ inheritAttrs: false })
defineProps({
  /** True when the current user is allowed to edit the participation rules. */
  editable: Boolean,
})
const agent = inject('agentApplication')
const {
  rules,
  loading,
  loadError,
  savingCapability,
  errors,
  fetchRules,
  saveRule,
  searchPeople,
} = useAgentPermissions(agent)
</script>
