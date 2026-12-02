import { FieldFormAdvancedSettingType } from '@baserow/modules/database/fieldFormAdvancedSettingTypes'
import SemanticSearchFieldSetting from '@baserow/modules/semantic_search/components/SemanticSearchFieldSetting'

export class SemanticSearchFieldFormAdvancedSettingType extends FieldFormAdvancedSettingType {
  static getType() {
    return 'semantic_search'
  }

  get component() {
    return SemanticSearchFieldSetting
  }

  getOrder() {
    return 10
  }
}
