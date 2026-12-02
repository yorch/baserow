import { markRaw } from 'vue'
import { BuilderSettingType } from '@baserow/modules/builder/builderSettingTypes'
import CustomCodeSettingComponent from '@baserow/modules/builder_extras/components/settings/CustomCodeSetting'

const CustomCodeSetting = markRaw(CustomCodeSettingComponent)

export class CustomCodeBuilderSettingsType extends BuilderSettingType {
  static getType() {
    return 'custom_code'
  }

  get name() {
    return this.app.$i18n.t('builderSettingTypes.customCode')
  }

  get icon() {
    return 'iconoir-code-brackets'
  }

  get component() {
    return CustomCodeSetting
  }

  getOrder() {
    return 17
  }
}
