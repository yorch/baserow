<template>
  <CrudTable
    v-bind="tableLayout"
    ref="table"
    class="management-table management-table--teams"
    :service="service"
    :columns="columns"
    row-id-key="id"
    :search-placeholder="$t('teamsTable.search')"
    :row-expandable="rowExpansion.isExpandable"
    :expand-column-key="rowExpansion.columnKey"
    @row-context="openContext"
    @manage-members="openMembers"
  >
    <template #row-expansion-toggle="{ row }">
      {{ rowExpansion.getToggleLabel(row) }}
    </template>
    <template #expanded-row="slotProps">
      <SubjectRoleAssignmentRows
        v-bind="{ ...slotProps, ...rowExpansion.getProps(slotProps.row) }"
        :workspace="workspace"
      />
    </template>
    <template #title="{ count }">
      {{
        $t('teamsTable.title', {
          teamCount: count,
          workspaceName: workspace.name,
        })
      }}
    </template>
    <template #empty>
      <div class="placeholder">
        <div class="placeholder__icon">
          <i class="baserow-icon-team" aria-hidden="true"></i>
        </div>
        <h2 class="placeholder__header">{{ $t('teamsTable.emptyTitle') }}</h2>
        <p class="placeholder__content">
          {{ $t('teamsTable.emptyDescription') }}
        </p>
      </div>
    </template>
    <template #primary-action>
      <Button
        v-if="canCreate"
        type="primary"
        size="large"
        icon="iconoir-plus"
        @click="$refs.createModal.show()"
      >
        {{ $t('teamsTable.createNew') }}
      </Button>
    </template>
    <template #menus>
      <EditTeamContext
        v-if="focusedTeam && canManage"
        ref="context"
        :can-manage-members="canManageMembers"
        :can-update="canUpdate"
        :can-delete="canDelete"
        @manage-members="openMembers(focusedTeam)"
        @edit="$refs.updateModal.show()"
        @delete="$refs.deleteModal.show()"
      />
    </template>
  </CrudTable>
  <CreateTeamModal
    ref="createModal"
    :workspace="workspace"
    @created="refresh"
  />
  <UpdateTeamModal
    v-if="focusedTeam && canUpdate"
    ref="updateModal"
    :workspace="workspace"
    :team="focusedTeam"
    @updated="refresh"
  />
  <DeleteTeamModal
    v-if="focusedTeam && canDelete"
    ref="deleteModal"
    :team="focusedTeam"
    @deleted="refresh"
  />
  <InviteModal
    ref="inviteModal"
    :workspace="workspace"
    :target="inviteTarget"
  />
</template>

<script setup>
import { computed, nextTick, ref } from 'vue'
import { useNuxtApp } from '#imports'
import CrudTable from '@baserow/modules/core/components/crudTable/CrudTable'
import InviteModal from '@baserow/modules/core/components/invitation/InviteModal'
import ManagementNameField from '@baserow/modules/core/components/settings/ManagementNameField'
import SimpleField from '@baserow/modules/core/components/crudTable/fields/SimpleField'
import LocalDateField from '@baserow/modules/core/components/crudTable/fields/LocalDateField'
import MoreField from '@baserow/modules/core/components/crudTable/fields/MoreField'
import CrudTableColumn from '@baserow/modules/core/crudTable/crudTableColumn'
import { getManagementTableLayout } from '@baserow/modules/core/utils/managementTable'
import TeamService from '@baserow/modules/rbac/services/team'
import { filterRoles } from '@baserow/modules/rbac/utils/roles'
import CreateTeamModal from '@baserow/modules/rbac/components/teams/CreateTeamModal'
import UpdateTeamModal from '@baserow/modules/rbac/components/teams/UpdateTeamModal'
import DeleteTeamModal from '@baserow/modules/rbac/components/teams/DeleteTeamModal'
import EditTeamContext from '@baserow/modules/rbac/components/teams/EditTeamContext'
import TeamMembersSummary from '@baserow/modules/rbac/components/teams/TeamMembersSummary'
import TeamRoleField from '@baserow/modules/rbac/components/teams/TeamRoleField'
import SubjectRoleAssignmentRows from '@baserow/modules/rbac/components/members/SubjectRoleAssignmentRows'

const props = defineProps({
  workspace: { type: Object, required: true },
})

const { $client, $i18n, $registry, $hasPermission } = useNuxtApp()

const table = ref(null)
const context = ref(null)
const inviteModal = ref(null)
const focusedTeam = ref(null)
const inviteTarget = ref({ type: 'team', team: { id: 0, name: '' } })

const can = (operation) =>
  $hasPermission(operation, props.workspace, props.workspace.id)
const canCreate = computed(() => can('enterprise.teams.create_team'))
const canUpdate = computed(() => can('enterprise.teams.team.update'))
const canDelete = computed(() => can('enterprise.teams.team.delete'))
const canManageMembers = computed(() => can('enterprise.teams.create_subject'))
const canManage = computed(
  () => canUpdate.value || canDelete.value || canManageMembers.value
)

const roles = computed(() =>
  filterRoles(props.workspace._.roles, {
    scopeType: 'workspace',
    subjectType: 'baserow_enterprise.Team',
  })
)

const service = computed(() => {
  const teamService = TeamService($client)
  teamService.options.urlParams = { workspaceId: props.workspace.id }
  return teamService
})

const rowExpansion = {
  columnKey: 'name',
  getProps: (row) => ({
    subjectType: 'baserow_enterprise.Team',
    subjectId: row.id,
  }),
  isExpandable: (row) => (row.role_assignment_count || 0) > 0,
  getToggleLabel: (row) =>
    $i18n.t('subjectRoleAssignments.toggle', {
      count: row.role_assignment_count || 0,
    }),
}

const columns = computed(() => {
  const result = [
    new CrudTableColumn(
      'name',
      $i18n.t('teamsTable.nameColumn'),
      ManagementNameField,
      false,
      true,
      false,
      {
        avatarComponent: $registry.get('subject', 'baserow_enterprise.Team')
          .avatarComponent,
      }
    ),
    new CrudTableColumn(
      'created_on',
      $i18n.t('teamsTable.createdColumn'),
      LocalDateField,
      false
    ),
    new CrudTableColumn(
      'subject_count',
      $i18n.t('teamsTable.subjectsColumn'),
      TeamMembersSummary,
      false,
      false,
      false,
      { workspace: props.workspace }
    ),
    new CrudTableColumn(
      'default_role',
      $i18n.t('teamsTable.roleColumn'),
      TeamRoleField,
      false,
      false,
      false,
      { roles: roles.value },
      '',
      $i18n.t('teamsTable.roleHelpText')
    ),
  ]
  if (canManage.value) {
    result.push(new CrudTableColumn(null, null, MoreField, false, false, true))
  }
  return result
})

const tableLayout = computed(() => {
  const layout = getManagementTableLayout(columns.value, 'default_role')
  layout.columnWidths.name = 'max(200px, 25cqw)'
  layout.columnWidths.created_on = 'clamp(96px, 12cqw, 160px)'
  layout.columnWidths.subject_count = 'auto'
  layout.columnWidths.default_role = '200px'
  layout.minTableWidth = '900px'
  return layout
})

function refresh() {
  table.value?.refresh({ silent: true })
}

async function openContext({ row, event, target }) {
  if (!canManage.value) return
  event?.preventDefault()
  focusedTeam.value = row
  await nextTick()
  context.value?.show(target || event.currentTarget, 'bottom', 'left', 4)
}

async function openMembers(team) {
  inviteTarget.value = { type: 'team', team }
  await nextTick()
  inviteModal.value.show()
}

defineExpose({ refresh })
</script>
