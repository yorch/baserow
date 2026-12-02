<template>
  <RoleSelectorButton
    v-tooltip="tooltip"
    :icon="selectedRole?.icon"
    :role-name="selectedRole?.name || ''"
    :read-only="isReadOnly"
    @click="onClick"
  />
</template>

<script setup>
import { computed } from 'vue'
import { useNuxtApp } from '#imports'
import RoleSelectorButton from '@baserow/modules/core/components/settings/RoleSelectorButton'

const props = defineProps({
  row: { type: Object, required: true },
  column: { type: Object, required: true },
})
const emit = defineEmits(['edit-role-context'])

const { $hasPermission, $i18n } = useNuxtApp()

// The role the backend stores for builders has always been called "member".
const roleUid = computed(() =>
  props.row.permissions === 'MEMBER' ? 'BUILDER' : props.row.permissions
)

const selectedRole = computed(() => {
  const { roles } = props.column.additionalProps
  return roles.find((role) => role.uid === roleUid.value)
})

const isReadOnly = computed(() => {
  const { additionalProps } = props.column
  return (
    additionalProps.userId === props.row.user_id ||
    !$hasPermission(
      'workspace.assign_role',
      props.row,
      additionalProps.workspaceId
    )
  )
})

// Members without a role of their own get the role of their teams, and those who
// have none need to be given access to the objects they work on.
const tooltip = computed(() => {
  if (roleUid.value === 'NO_ACCESS') {
    return $i18n.t('membersRoleField.noAccessHelpText')
  }
  if (roleUid.value === 'ADMIN') {
    return $i18n.t('membersRoleField.adminFullAccessHelpText')
  }
  const teamRole = props.row.team_workspace_role
  if (roleUid.value === 'NO_ROLE_LOW_PRIORITY' && teamRole) {
    const names = teamRole.teams.map(({ name }) => name)
    return $i18n.t('membersRoleField.teamRole', {
      role: teamRole.role_uid,
      teams: names.join(', '),
    })
  }
  return null
})

function onClick(event) {
  emit('edit-role-context', {
    row: props.row,
    event,
    target: event.currentTarget,
    time: Date.now(),
  })
}
</script>
