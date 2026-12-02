import { Registerable } from '@baserow/modules/core/registry'

export class RealtimePushTwoWaySyncStrategyType extends Registerable {
  static getType() {
    return 'realtime_push'
  }

  getDescription() {
    return this.app.$i18n.t('twoWaySyncStrategy.realtimePushDescription')
  }
}
