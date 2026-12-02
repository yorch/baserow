import { InvitationRouteType } from '@baserow/modules/core/invitationRouteTypes'
import MemberInvitationRoute from '@baserow/modules/rbac/components/invitation/MemberInvitationRoute'
import TeamMembersInvitationRoute from '@baserow/modules/rbac/components/invitation/TeamMembersInvitationRoute'

/**
 * Gives existing members, identities and teams a role on one object, or invites
 * new people by email with a role on it.
 */
export class MemberInvitationRouteType extends InvitationRouteType {
  static getType() {
    return 'member'
  }

  getIconClass() {
    return 'iconoir-community'
  }

  getName() {
    return this.$t('memberInvitationRoute.name')
  }

  getComponent() {
    return MemberInvitationRoute
  }

  isEnabled(workspace, target) {
    return target.type === 'scope'
  }

  getOrder() {
    return 0
  }
}

/**
 * Adds people to a team, or invites new ones by email into it.
 */
export class TeamMembersInvitationRouteType extends InvitationRouteType {
  static getType() {
    return 'team-members'
  }

  getIconClass() {
    return 'baserow-icon-team'
  }

  getName() {
    return this.$t('teamMembersRoute.name')
  }

  getComponent() {
    return TeamMembersInvitationRoute
  }

  isEnabled(workspace, target) {
    return target.type === 'team'
  }

  getOrder() {
    return 0
  }
}
