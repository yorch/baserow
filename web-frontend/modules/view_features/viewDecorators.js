import { ViewDecoratorType } from '@baserow/modules/database/viewDecorators'
import LeftBorderColorViewDecorator from '@baserow/modules/view_features/components/decorator/LeftBorderColorViewDecorator'
import BackgroundColorViewDecorator from '@baserow/modules/view_features/components/decorator/BackgroundColorViewDecorator'
import leftBorderDecoratorImage from '@baserow/modules/view_features/assets/images/leftBorderDecorator.svg?url'
import backgroundDecoratorImage from '@baserow/modules/view_features/assets/images/backgroundDecorator.svg?url'

/**
 * The views that can show decorations. The decorations are never shown in publicly
 * shared views.
 */
const DECORATED_VIEW_TYPES = [
  'grid',
  'gallery',
  'kanban',
  'calendar',
  'timeline',
]

class ColorViewDecoratorType extends ViewDecoratorType {
  /**
   * The view type of a decorated view must support decorations and the view must not
   * be shown publicly.
   */
  isCompatible(view) {
    const isPublic = this.app.$store.getters['page/view/public/getIsPublic']
    return DECORATED_VIEW_TYPES.includes(view.type) && !isPublic
  }

  /**
   * A view can only have one decoration of each of the color types.
   */
  canAdd({ view }) {
    const { $i18n: i18n } = this.app
    if ((view.decorations || []).some(({ type }) => type === this.type)) {
      return [false, i18n.t('viewDecoratorType.onlyOneDecoratorPerView')]
    }
    return [true]
  }
}

export class LeftBorderColorViewDecoratorType extends ColorViewDecoratorType {
  static getType() {
    return 'left_border_color'
  }

  getName() {
    const { $i18n: i18n } = this.app
    return i18n.t('viewDecoratorType.leftBorderColor')
  }

  getDescription() {
    const { $i18n: i18n } = this.app
    return i18n.t('viewDecoratorType.leftBorderColorDescription')
  }

  getImage() {
    return leftBorderDecoratorImage
  }

  getPlace() {
    return 'first_cell'
  }

  getComponent(workspaceId) {
    return LeftBorderColorViewDecorator
  }
}

export class BackgroundColorViewDecoratorType extends ColorViewDecoratorType {
  static getType() {
    return 'background_color'
  }

  getName() {
    const { $i18n: i18n } = this.app
    return i18n.t('viewDecoratorType.backgroundColor')
  }

  getDescription() {
    const { $i18n: i18n } = this.app
    return i18n.t('viewDecoratorType.backgroundColorDescription')
  }

  getImage() {
    return backgroundDecoratorImage
  }

  getPlace() {
    return 'wrapper'
  }

  getComponent(workspaceId) {
    return BackgroundColorViewDecorator
  }
}
