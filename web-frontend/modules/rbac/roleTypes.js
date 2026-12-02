import { AdminRoleType, MemberRoleType } from '@baserow/modules/core/roleTypes'

/**
 * The roles of the permission manager `role`. Every workspace has them, so none of
 * them is ever deactivated. The `allowedScopeTypes` tell where a role can be given:
 * administrators and builders can't be given on a single view, and the role that
 * says "look at the roles somewhere else" only makes sense on the workspace.
 */

export class RbacAdminRoleType extends AdminRoleType {
  get allowedScopeTypes() {
    return ['workspace', 'application', 'database_table']
  }
}

/**
 * The stored role of the members that have no better one, kept for the backend
 * but never offered: it is a builder, as the role has always been called.
 */
export class RbacMemberRoleType extends MemberRoleType {
  isVisible() {
    return false
  }

  getIsDefaultForInvitations() {
    return false
  }
}

class RbacRoleType extends MemberRoleType {
  getIsDefaultForInvitations() {
    return false
  }

  getUid() {
    return this.constructor.uid
  }

  getName() {
    return this.app.$i18n.t(`roles.${this.constructor.getType()}.name`)
  }

  getDescription() {
    return this.app.$i18n.t(`roles.${this.constructor.getType()}.description`)
  }
}

export class BuilderRoleType extends RbacRoleType {
  static uid = 'BUILDER'

  static getType() {
    return 'builder'
  }

  getIconClass() {
    return 'iconoir-tools'
  }

  get allowedScopeTypes() {
    return ['workspace', 'application', 'database_table']
  }
}

export class EditorRoleType extends RbacRoleType {
  static uid = 'EDITOR'

  static getType() {
    return 'editor'
  }

  getIconClass() {
    return 'iconoir-edit-pencil'
  }
}

export class CommenterRoleType extends RbacRoleType {
  static uid = 'COMMENTER'

  static getType() {
    return 'commenter'
  }

  getIconClass() {
    return 'iconoir-chat-bubble'
  }
}

export class ViewerRoleType extends RbacRoleType {
  static uid = 'VIEWER'

  static getType() {
    return 'viewer'
  }

  getIconClass() {
    return 'iconoir-eye-empty'
  }

  getIsDefaultForInvitations() {
    return true
  }
}

export class NoAccessRoleType extends RbacRoleType {
  static uid = 'NO_ACCESS'

  static getType() {
    return 'noAccess'
  }

  getIconClass() {
    return 'iconoir-eye-off'
  }
}

export class NoRoleLowPriorityRoleType extends RbacRoleType {
  static uid = 'NO_ROLE_LOW_PRIORITY'

  static getType() {
    return 'noRoleLowPriority'
  }

  getIconClass() {
    return 'iconoir-minus'
  }

  getInvitationSubtitle() {
    return this.app.$i18n.t('shareScope.pendingNoWorkspaceRole')
  }

  get allowedScopeTypes() {
    return ['workspace']
  }

  get allowedSubjectTypes() {
    return ['auth.User']
  }
}

export const RBAC_ROLE_TYPES = [
  RbacAdminRoleType,
  RbacMemberRoleType,
  BuilderRoleType,
  EditorRoleType,
  CommenterRoleType,
  ViewerRoleType,
  NoAccessRoleType,
  NoRoleLowPriorityRoleType,
]
