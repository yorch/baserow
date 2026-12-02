import { AdminType } from '@baserow/modules/core/adminTypes'

export class DataScannerAdminType extends AdminType {
  static getType() {
    return 'data-scanner'
  }

  getIconClass() {
    return 'iconoir-search-engine'
  }

  getName() {
    return this.app.$i18n.t('adminType.DataScanner')
  }

  getRouteName() {
    return 'admin-data-scanner'
  }

  getOrder() {
    return 140
  }
}
