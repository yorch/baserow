import { BaserowPlugin } from '@baserow/modules/core/plugins'
import {
  getCustomCodeHeadEntries,
  hasCustomCode,
} from '@baserow/modules/builder_extras/utils/customCode'

export class BuilderExtrasPlugin extends BaserowPlugin {
  static getType() {
    return 'builder_extras'
  }

  getBackendUrl() {
    const config = this.app.$config || {}
    return config.public?.publicBackendUrl || ''
  }

  /**
   * Adds the custom CSS, JS and external scripts of the application to the head
   * of every page. The custom head HTML is added while rendering, see `plugin.js`.
   */
  getBuilderApplicationHeaderAddition({ builder, mode }) {
    return getCustomCodeHeadEntries({
      backendUrl: this.getBackendUrl(),
      builder,
      mode,
      restrictAuthorCode: this.isAuthorCodeRestricted(),
    })
  }

  /**
   * Whether code written by the application's editors must not run on this page,
   * because it could act as the logged-in user. Restricted when unknown.
   */
  isAuthorCodeRestricted() {
    const check = this.app?.$isAuthorCodeRestricted
    return typeof check === 'function' ? Boolean(check()) : true
  }

  hasBuilderAuthorCode({ builder }) {
    return hasCustomCode(builder)
  }
}
