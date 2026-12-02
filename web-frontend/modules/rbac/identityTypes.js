import { markRaw } from 'vue'
import { IdentityExtensionType } from '@baserow/modules/core/identityExtensionTypes'
import { IdentitySettingsType } from '@baserow/modules/core/identitySettingsTypes'
import CrudTableColumn from '@baserow/modules/core/crudTable/crudTableColumn'
import IdentityTeamsCell from '@baserow/modules/rbac/components/identities/IdentityTeamsCell'
import IdentityTeamsFormFieldComponent from '@baserow/modules/rbac/components/identities/IdentityTeamsFormField'

const IdentityTeamsFormField = markRaw(IdentityTeamsFormFieldComponent)

function canListTeams(app, workspace) {
  return app.$hasPermission(
    'enterprise.teams.list_teams',
    workspace,
    workspace.id
  )
}

/**
 * Shows the teams of every identity in the identities table.
 */
export class RbacIdentityExtensionType extends IdentityExtensionType {
  static getType() {
    return 'rbac_teams'
  }

  isActive(workspace) {
    return canListTeams(this.app, workspace)
  }

  mutateColumns(columns, { workspace }) {
    const index = columns.findIndex(({ key }) => key === 'role_uid')
    const column = new CrudTableColumn(
      'teams',
      this.$t('rbacIdentities.teams'),
      IdentityTeamsCell,
      false
    )
    columns.splice(index === -1 ? columns.length : index + 1, 0, column)
    return columns
  }
}

/**
 * Lets the identity form pick the teams of the identity.
 */
export class RbacIdentityTeamsSettingsType extends IdentitySettingsType {
  static getType() {
    return 'teams'
  }

  get name() {
    return this.$t('rbacIdentities.teams')
  }

  get icon() {
    return 'baserow-icon-team'
  }

  get component() {
    return IdentityTeamsFormField
  }

  getOrder() {
    return 5
  }

  isActive(workspace) {
    return canListTeams(this.app, workspace)
  }

  getInitialValues(identity) {
    return { team_ids: (identity?.teams || []).map(({ id }) => id) }
  }

  getSubmitValues({ team_ids: teamIds }) {
    return { team_ids: teamIds || [] }
  }
}
