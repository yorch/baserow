import { RBAC_ROLE_TYPES } from '@baserow/modules/rbac/roleTypes'
import { RolePermissionManagerType } from '@baserow/modules/rbac/permissionManagerTypes'
import { TeamSubjectType } from '@baserow/modules/rbac/subjectTypes'
import { TeamsWorkspaceSettingsPageType } from '@baserow/modules/rbac/workspaceSettingsPageTypes'
import {
  ScopeInvitationTargetType,
  TeamInvitationTargetType,
} from '@baserow/modules/rbac/invitationTargetTypes'
import {
  MemberInvitationRouteType,
  TeamMembersInvitationRouteType,
} from '@baserow/modules/rbac/invitationRouteTypes'
import {
  ScopesInvitationDataType,
  TeamsInvitationDataType,
} from '@baserow/modules/rbac/invitationDataTypes'
import { RbacMembersPagePluginType } from '@baserow/modules/rbac/membersPagePluginTypes'
import {
  RbacIdentityExtensionType,
  RbacIdentityTeamsSettingsType,
} from '@baserow/modules/rbac/identityTypes'
import { RbacPlugin } from '@baserow/modules/rbac/plugins'
import { RestrictedViewOwnershipType } from '@baserow/modules/rbac/viewOwnershipTypes'

export default defineNuxtPlugin({
  name: 'rbac',
  dependsOn: ['core', 'database'],
  setup(nuxtApp) {
    const context = { app: nuxtApp }
    const { $registry } = nuxtApp

    $registry.register('plugin', new RbacPlugin(context))
    $registry.register(
      'viewOwnershipType',
      new RestrictedViewOwnershipType(context)
    )
    $registry.register(
      'permissionManager',
      new RolePermissionManagerType(context)
    )

    // The admin and member role types of core are replaced, as they are registered
    // with the same type.
    RBAC_ROLE_TYPES.forEach((RoleType) =>
      $registry.register('roles', new RoleType(context))
    )

    $registry.register('subject', new TeamSubjectType(context))
    $registry.register(
      'workspaceSettingsPage',
      new TeamsWorkspaceSettingsPageType(context)
    )

    $registry.register(
      'invitationTarget',
      new ScopeInvitationTargetType(context)
    )
    $registry.register(
      'invitationTarget',
      new TeamInvitationTargetType(context)
    )
    $registry.register(
      'invitationRoute',
      new MemberInvitationRouteType(context)
    )
    $registry.register(
      'invitationRoute',
      new TeamMembersInvitationRouteType(context)
    )
    $registry.register('invitationData', new ScopesInvitationDataType(context))
    $registry.register('invitationData', new TeamsInvitationDataType(context))

    $registry.register(
      'membersPagePlugins',
      new RbacMembersPagePluginType(context)
    )
    $registry.register(
      'identityExtension',
      new RbacIdentityExtensionType(context)
    )
    $registry.register(
      'identitySettings',
      new RbacIdentityTeamsSettingsType(context)
    )
  },
})
