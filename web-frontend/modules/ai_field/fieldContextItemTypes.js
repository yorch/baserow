import { Registerable } from '@baserow/modules/core/registry'
import GenerateAIValuesContextItem from '@baserow/modules/ai_field/components/GenerateAIValuesContextItem'

/**
 * Adds "generate values" to the context menu of the AI fields.
 */
export class GenerateAIValuesFieldContextItemType extends Registerable {
  static getType() {
    return 'generate_ai_values'
  }

  getComponent() {
    return GenerateAIValuesContextItem
  }
}
