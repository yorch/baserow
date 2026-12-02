import { AdminType } from '@baserow/modules/core/adminTypes'

export class AuditLogAdminType extends AdminType {
  static getType() {
    return 'audit-log'
  }

  getIconClass() {
    return 'iconoir-journal'
  }

  getName() {
    return this.app.$i18n.t('adminType.auditLog')
  }

  getRouteName() {
    return 'admin-audit-log'
  }

  getOrder() {
    return 150
  }
}
