import { AIProviderModelFeatureType } from '@baserow/modules/core/aiProviderModelFeatureTypes'

export class AIFieldsAIProviderModelFeatureType extends AIProviderModelFeatureType {
  /**
   * @returns {string} The eligibility identifier shared with the backend.
   */
  static getType() {
    return 'ai_fields'
  }

  getName() {
    return this.app.$i18n.t('aiFieldsAIProviderModelFeature.name')
  }

  getDescription() {
    return this.app.$i18n.t('aiFieldsAIProviderModelFeature.description')
  }
}
