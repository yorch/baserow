import { MembersPagePluginType } from '@baserow/modules/database/membersPagePluginTypes'
import CrudTableColumn from '@baserow/modules/core/crudTable/crudTableColumn'
import MembersRoleField from '@baserow/modules/rbac/components/members/MembersRoleField'
import UserTeamsField from '@baserow/modules/rbac/components/members/UserTeamsField'
import HighestRoleField from '@baserow/modules/rbac/components/members/HighestRoleField'
import SubjectRoleAssignmentRows from '@baserow/modules/rbac/components/members/SubjectRoleAssignmentRows'
import { filterRoles } from '@baserow/modules/rbac/utils/roles'

function insertBefore(columns, key, ...newColumns) {
  const index = columns.findIndex((column) => column.key === key)
  if (index === -1) {
    return [...columns, ...newColumns]
  }
  return [...columns.slice(0, index), ...newColumns, ...columns.slice(index)]
}

/**
 * Adds the teams and the highest role to the members table, and makes the role
 * column show and change every role instead of just administrator and member. A
 * row expands into the roles the member has on applications, tables and views.
 */
export class RbacMembersPagePluginType extends MembersPagePluginType {
  static getType() {
    return 'rbac_members_columns'
  }

  mutateMembersTableColumns(columns, { workspace }) {
    const roleColumn = columns.find(({ key }) => key === 'permissions')
    const roles = filterRoles(workspace._.roles, {
      scopeType: 'workspace',
      subjectType: 'auth.User',
    })
    if (roleColumn) {
      roleColumn.cellComponent = MembersRoleField
      roleColumn.additionalProps = { ...roleColumn.additionalProps, roles }
      roleColumn.helpText = this.$t('membersPagePlugin.roleHelpText')
    }

    return insertBefore(
      columns,
      'two_factor_auth',
      new CrudTableColumn(
        'teams',
        this.$t('membersSettings.membersTable.columns.teams'),
        UserTeamsField,
        false,
        false,
        false,
        {}
      ),
      new CrudTableColumn(
        'highest_role_uid',
        this.$t('membersSettings.membersTable.columns.highestRole'),
        HighestRoleField,
        false,
        false,
        false,
        {},
        '',
        this.$t('membersSettings.membersTable.columns.highestRoleHelpText')
      )
    )
  }

  mutateAdminUsersTableColumns(columns, context) {
    return [
      ...columns,
      new CrudTableColumn(
        'highest_role_uid',
        this.$t('membersSettings.membersTable.columns.highestRole'),
        HighestRoleField,
        false,
        false,
        false,
        {},
        '',
        this.$t(
          'membersSettings.membersTable.columns.highestRoleInstanceHelpText'
        )
      ),
    ]
  }

  getRowExpansion({ workspace }) {
    return {
      component: SubjectRoleAssignmentRows,
      columnKey: 'permissions',
      getProps: (row) => ({
        subjectType: 'auth.User',
        subjectId: row.user_id,
      }),
      isExpandable: (row) => (row.role_assignment_count || 0) > 0,
      getToggleLabel: (row) =>
        this.$t('subjectRoleAssignments.toggle', {
          count: row.role_assignment_count || 0,
        }),
    }
  }
}
