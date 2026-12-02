import { InvitationDataType } from '@baserow/modules/core/invitationDataTypes'

/**
 * Names the objects a pending invitation grants a role on, like
 * "Customers (table, Editor)".
 */
export class ScopesInvitationDataType extends InvitationDataType {
  static getType() {
    return 'scopes'
  }

  getOrder() {
    return 10
  }

  getTargets(workspace, invitation) {
    return (invitation.scopes || []).map((scope) => {
      const type = this.$t(`shareScope.scopeType_${scope.scope_type}`)
      const role =
        workspace._.roles.find(({ uid }) => uid === scope.role)?.name ??
        scope.role
      const description = this.$t('invitationDataType.scope', {
        name: scope.name,
        type: type.toLowerCase(),
        role,
      })
      return { name: scope.name, description }
    })
  }
}

/**
 * Names the teams a pending invitation adds the person to.
 */
export class TeamsInvitationDataType extends InvitationDataType {
  static getType() {
    return 'teams'
  }

  getOrder() {
    return 20
  }

  getTargets(workspace, invitation) {
    return (invitation.teams || []).map((team) => ({
      name: team.name,
      description: this.$t('invitationDataType.team', { name: team.name }),
    }))
  }
}
