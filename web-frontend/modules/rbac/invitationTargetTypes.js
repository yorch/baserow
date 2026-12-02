import { InvitationTargetType } from '@baserow/modules/core/invitationTargetTypes'
import RoleAssignmentService from '@baserow/modules/rbac/services/roleAssignments'
import TeamService from '@baserow/modules/rbac/services/team'
import { filterRoles } from '@baserow/modules/rbac/utils/roles'
import { isAllowedSomewhere } from '@baserow/modules/rbac/permissionManagerTypes'

export const SCOPE_TYPES = ['application', 'database_table', 'database_view']

export const ROLE_MANAGEMENT_OPERATIONS = [
  'application.update_role',
  'database.table.update_role',
  'database.table.view.update_role',
]

/**
 * The permissions object of the `role` permission manager of the workspace, or
 * null while it isn't loaded.
 */
export function getRolePermissions(workspace) {
  const entry = (workspace?._?.permissions || []).find(
    ({ name }) => name === 'role'
  )
  return entry ? entry.permissions : null
}

function emitSubmitted(app, workspace, data, email) {
  // Lets the pending invitations table pick up the new row.
  app.$bus.$emit('invite-submitted', {
    id: data.invitation_id ?? data.id,
    workspace: workspace.id,
    email,
  })
}

/**
 * People are invited to one application, table or view of the workspace, with a
 * role on only that object. The target is `{ type: 'scope', scopeType, scope }`.
 */
export class ScopeInvitationTargetType extends InvitationTargetType {
  static getType() {
    return 'scope'
  }

  getRoles(workspace, target) {
    return filterRoles(workspace._.roles, {
      scopeType: target.scopeType,
      subjectType: 'auth.User',
    }).filter((role) => role.uid !== 'NO_ACCESS')
  }

  getNavigationLabel(workspace, target) {
    return this.$t(`shareScope.scopeType_${target.scopeType}`)
  }

  getTitle(workspace, target) {
    return this.$t('scopeInvitationTarget.title', { name: target.scope.name })
  }

  getSubtitle(workspace, target) {
    const parents = [workspace.name, ...(target.parents || [])]
    return parents.join(' / ')
  }

  async sendInvitation(workspace, target, values) {
    const { data } = await RoleAssignmentService(
      this.app.$client
    ).createScopedInvitation(workspace.id, {
      email: values.email,
      roleUid: values.permissions,
      scopeId: target.scope.id,
      scopeType: target.scopeType,
      captchaToken: values.captchaToken,
    })
    emitSubmitted(this.app, workspace, data, values.email)
    return data
  }

  // Views can only be shared with the people who may open them, so they have no
  // links.
  supportsInvitationLinks(workspace, target) {
    return target.scopeType !== 'database_view'
  }

  async fetchInvitationLinks(workspace, target) {
    const { data } = await RoleAssignmentService(
      this.app.$client
    ).getScopedInvitationLinks(workspace.id, target.scope.id, target.scopeType)
    return data
  }

  async createInvitationLink(workspace, target, permissions) {
    const { data } = await RoleAssignmentService(
      this.app.$client
    ).createScopedInvitationLink(workspace.id, {
      permissions,
      scopeId: target.scope.id,
      scopeType: target.scopeType,
    })
    return data
  }

  async updateInvitationLink(workspace, target, invitationLink, values) {
    const { data } = await RoleAssignmentService(
      this.app.$client
    ).updateScopedInvitationLink(invitationLink.id, values)
    return data
  }

  async deleteInvitationLink(workspace, target, invitationLink) {
    await RoleAssignmentService(this.app.$client).deleteScopedInvitationLink(
      invitationLink.id
    )
  }

  getInvitationLinkAdminWarning(workspace, target) {
    return this.$t('scopeInvitationTarget.linkAdminWarning', {
      type: this.getNavigationLabel(workspace, target).toLowerCase(),
    })
  }

  getInvitationLinkDeleteWarning(workspace, target) {
    return this.$t('scopeInvitationTarget.linkDeleteWarning', {
      type: this.getNavigationLabel(workspace, target).toLowerCase(),
    })
  }

  canManageInvitationLinks(workspace) {
    const permissions = getRolePermissions(workspace)
    return ROLE_MANAGEMENT_OPERATIONS.some((operation) =>
      isAllowedSomewhere(permissions, operation)
    )
  }

  getTargetFromInvitationLink(workspace, invitationLink) {
    if (!SCOPE_TYPES.includes(invitationLink.scope_type)) {
      return null
    }
    return {
      type: this.getType(),
      scopeType: invitationLink.scope_type,
      scope: {
        id: invitationLink.scope_id,
        name: invitationLink.scope_name ?? `#${invitationLink.scope_id}`,
      },
    }
  }

  getInvitationLinkTargetName(workspace, target) {
    return this.$t('scopeInvitationTarget.linkTargetName', {
      type: this.getNavigationLabel(workspace, target),
      name: target.scope.name,
    })
  }
}

/**
 * People are invited to a team: they get the role of the team on everything the
 * team has access to. The target is `{ type: 'team', team }`.
 */
export class TeamInvitationTargetType extends InvitationTargetType {
  static getType() {
    return 'team'
  }

  // The role comes from the team.
  getRoles() {
    return []
  }

  getNavigationLabel(workspace, target) {
    return this.$t('teamInvitationTarget.navigationLabel')
  }

  getTitle(workspace, target) {
    return this.$t('teamInvitationTarget.title', { name: target.team.name })
  }

  getSubtitle(workspace, target) {
    return this.$t('teamInvitationTarget.subtitle', { name: workspace.name })
  }

  async sendInvitation(workspace, target, values) {
    const { data } = await TeamService(this.app.$client).createInvitation(
      target.team.id,
      { email: values.email, captchaToken: values.captchaToken }
    )
    emitSubmitted(this.app, workspace, data, values.email)
    return data
  }

  supportsInvitationLinks(workspace) {
    return (
      this.app.$hasPermission(
        'enterprise.teams.create_subject',
        workspace,
        workspace.id
      ) &&
      this.app.$hasPermission(
        'workspace.create_invitation_link',
        workspace,
        workspace.id
      )
    )
  }

  async fetchInvitationLinks(workspace, target) {
    const { data } = await TeamService(this.app.$client).fetchInvitationLinks(
      target.team.id
    )
    return data
  }

  async createInvitationLink(workspace, target) {
    const { data } = await TeamService(this.app.$client).createInvitationLink(
      target.team.id
    )
    return data
  }

  async updateInvitationLink(workspace, target, invitationLink, values) {
    const { data } = await TeamService(this.app.$client).updateInvitationLink(
      target.team.id,
      invitationLink.id,
      values
    )
    return data
  }

  async deleteInvitationLink(workspace, target, invitationLink) {
    await TeamService(this.app.$client).deleteInvitationLink(
      target.team.id,
      invitationLink.id
    )
  }

  getInvitationLinkRole(workspace, target) {
    return (
      workspace._.roles.find((role) => role.uid === target.team.default_role) ||
      null
    )
  }

  getInvitationLinkRoleHelpText() {
    return this.$t('teamInvitationTarget.linkRoleHelpText')
  }

  invitationLinkGrantsAdmin(workspace, target) {
    return target.team.default_role === 'ADMIN'
  }

  getInvitationLinkAdminWarning() {
    return this.$t('teamInvitationTarget.linkAdminWarning')
  }

  canManageInvitationLinks(workspace) {
    return this.supportsInvitationLinks(workspace)
  }

  getInvitationLinkTargetName(workspace, target) {
    return this.$t('teamInvitationTarget.linkTargetName', {
      name: target.team.name,
    })
  }
}
