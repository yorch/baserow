import { FormViewModeType } from '@baserow/modules/database/formViewModeTypes'
import FormViewModeSurvey from '@baserow/modules/view_features/components/form/FormViewModeSurvey'
import FormViewModePreviewSurvey from '@baserow/modules/view_features/components/form/FormViewModePreviewSurvey'

export class FormViewSurveyModeType extends FormViewModeType {
  static getType() {
    return 'survey'
  }

  getName() {
    const { $i18n: i18n } = this.app
    return i18n.t('formViewModeType.survey')
  }

  getDescription() {
    const { $i18n: i18n } = this.app
    return i18n.t('formViewModeType.surveyDescription')
  }

  getIconClass() {
    return 'iconoir-reports'
  }

  getPreviewComponent() {
    return FormViewModePreviewSurvey
  }

  getFormComponent() {
    return FormViewModeSurvey
  }
}
