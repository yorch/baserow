import { ConfigureDataSyncType } from '@baserow/modules/database/configureDataSyncTypes'
import ConfigureDataSyncPeriodicInterval from '@baserow/modules/data_sync_types/components/dataSync/ConfigureDataSyncPeriodicInterval'

export class PeriodicIntervalFieldsConfigureDataSyncType extends ConfigureDataSyncType {
  static getType() {
    return 'periodic-interval'
  }

  get name() {
    return this.app.$i18n.t('configureDataSyncPeriodicInterval.name')
  }

  get iconClass() {
    return 'iconoir-timer'
  }

  get component() {
    return ConfigureDataSyncPeriodicInterval
  }
}
