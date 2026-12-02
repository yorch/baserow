<template>
  <FormGroup
    :label="$t('rbacIdentities.teams')"
    :helper-text="$t('rbacIdentities.teamsHelpText')"
    class="identity-teams-form-field"
  >
    <div v-if="loading" class="loading"></div>
    <p v-else-if="failed" class="identity-teams-form-field__error">
      {{ $t('rbacIdentities.teamsLoadError') }}
    </p>
    <p v-else-if="teams.length === 0" class="identity-teams-form-field__empty">
      {{ $t('rbacIdentities.noTeamsInWorkspace') }}
    </p>
    <ul v-else class="identity-teams-form-field__list">
      <li v-for="team in teams" :key="team.id">
        <Checkbox
          :checked="selected.includes(team.id)"
          @update:model-value="toggle(team.id)"
        >
          {{ team.name }}
        </Checkbox>
      </li>
    </ul>
  </FormGroup>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useNuxtApp } from '#imports'
import TeamService from '@baserow/modules/rbac/services/team'

const props = defineProps({
  modelValue: { type: Object, required: true },
  workspace: { type: Object, required: true },
  identity: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue'])

const { $client } = useNuxtApp()

const teams = ref([])
const loading = ref(true)
const failed = ref(false)

const selected = computed(() => props.modelValue.team_ids || [])

function toggle(teamId) {
  const team_ids = selected.value.includes(teamId)
    ? selected.value.filter((id) => id !== teamId)
    : [...selected.value, teamId]
  emit('update:modelValue', { ...props.modelValue, team_ids })
}

onMounted(async () => {
  try {
    const { data } = await TeamService($client).fetchAll(props.workspace.id)
    teams.value = data
  } catch (error) {
    failed.value = true
  } finally {
    loading.value = false
  }
})
</script>
