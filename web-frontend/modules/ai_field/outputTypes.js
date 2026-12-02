import { Registerable } from '@baserow/modules/core/registry'

/**
 * Describes what an AI field generates. The AI field type delegates everything
 * about the cells (components, sorting, filtering, copy and paste, ...) to the
 * regular field type that stores the generated values.
 */
export class AIFieldOutputType extends Registerable {
  /**
   * @returns {string} The name of the regular field type that stores the values.
   */
  getBaserowFieldType() {
    throw new Error('Must be implemented by the output type.')
  }

  getName() {
    throw new Error('Must be implemented by the output type.')
  }

  /**
   * @returns {boolean} Whether the form asks for the options the model chooses from.
   */
  hasSelectOptions() {
    return false
  }

  /**
   * @returns {boolean} Whether the form offers rich text formatting.
   */
  hasRichText() {
    return false
  }

  /**
   * @returns {object} The values the form starts with for this output type.
   */
  getDefaultValues() {
    return {}
  }
}

export class AIFieldTextOutputType extends AIFieldOutputType {
  static getType() {
    return 'text'
  }

  getBaserowFieldType() {
    return 'long_text'
  }

  getName() {
    return this.app.$i18n.t('aiFieldOutputType.text')
  }

  hasRichText() {
    return true
  }
}

export class AIFieldChoiceOutputType extends AIFieldOutputType {
  static getType() {
    return 'choice'
  }

  getBaserowFieldType() {
    return 'single_select'
  }

  getName() {
    return this.app.$i18n.t('aiFieldOutputType.choice')
  }

  hasSelectOptions() {
    return true
  }
}
