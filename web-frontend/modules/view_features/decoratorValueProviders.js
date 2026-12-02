import { DecoratorValueProviderType } from '@baserow/modules/database/decoratorValueProviders'
import { matchSearchFilters } from '@baserow/modules/database/utils/view'
import { randomColor } from '@baserow/modules/core/utils/colors'
import { uuid } from '@baserow/modules/core/utils/string'
import {
  BackgroundColorViewDecoratorType,
  LeftBorderColorViewDecoratorType,
} from '@baserow/modules/view_features/viewDecorators'
import SingleSelectColorValueProviderForm from '@baserow/modules/view_features/components/decorator/SingleSelectColorValueProviderForm'
import ConditionalColorValueProviderForm from '@baserow/modules/view_features/components/decorator/ConditionalColorValueProviderForm'

export class SingleSelectColorValueProviderType extends DecoratorValueProviderType {
  static getType() {
    return 'single_select_color'
  }

  getName() {
    const { $i18n: i18n } = this.app
    return i18n.t('decoratorValueProviderType.singleSelectColor')
  }

  getDescription() {
    const { $i18n: i18n } = this.app
    return i18n.t('decoratorValueProviderType.singleSelectColorDescription')
  }

  getIconClass() {
    return 'baserow-icon-single-select'
  }

  getCompatibleDecoratorTypes() {
    return [LeftBorderColorViewDecoratorType, BackgroundColorViewDecoratorType]
  }

  getFormComponent() {
    return SingleSelectColorValueProviderForm
  }

  getDefaultConfiguration({ fields }) {
    const field = fields.find(({ type }) => type === 'single_select')
    return { field_id: field ? field.id : null }
  }

  getValue({ options, fields, row }) {
    return row?.[`field_${options.field_id}`]?.color || ''
  }
}

export class ConditionalColorValueProviderType extends DecoratorValueProviderType {
  static getType() {
    return 'conditional_color'
  }

  getName() {
    const { $i18n: i18n } = this.app
    return i18n.t('decoratorValueProviderType.conditionalColor')
  }

  getDescription() {
    const { $i18n: i18n } = this.app
    return i18n.t('decoratorValueProviderType.conditionalColorDescription')
  }

  getIconClass() {
    return 'iconoir-filter'
  }

  getCompatibleDecoratorTypes() {
    return [LeftBorderColorViewDecoratorType, BackgroundColorViewDecoratorType]
  }

  getFormComponent() {
    return ConditionalColorValueProviderForm
  }

  getDefaultConfiguration({ fields }) {
    return {
      default: null,
      colors: [ConditionalColorValueProviderType.getDefaultColorConf()],
    }
  }

  /**
   * Returns the color of the first entry of the configuration of which the
   * conditions are matched by the row. A color without conditions always matches. A
   * row that isn't stored yet, like a placeholder, never gets a color.
   */
  getValue({ options, fields, row }) {
    if (!row || row.id === undefined || row.id === -1) {
      return ''
    }

    for (const color of options.colors || []) {
      if (this.colorMatches(color, fields, row)) {
        return color.color
      }
    }
    return ''
  }

  colorMatches(color, fields, row) {
    const filters = color.filters || []
    if (filters.length === 0) {
      return true
    }

    // A condition that has no field or filter type yet, or of which the field is
    // gone, can't be evaluated.
    const usableFilters = filters.filter(
      (filter) =>
        filter.type && fields.some((field) => field.id === filter.field)
    )
    if (usableFilters.length === 0) {
      return false
    }

    try {
      return matchSearchFilters(
        this.app.$registry,
        color.operator || 'AND',
        usableFilters,
        color.filter_groups || [],
        fields,
        row
      )
    } catch (error) {
      return false
    }
  }

  /**
   * Returns the first field that can be used in a filter, with a filter type that is
   * compatible with it, as a new condition.
   */
  static getDefaultFilterConf(registry, { fields, filterGroupId = null }) {
    const filterTypes = Object.values(registry.getAll('viewFilter'))
    let field = null
    let filterType = null
    for (const candidate of fields) {
      const compatible = filterTypes.find((type) =>
        type.fieldIsCompatible(candidate)
      )
      if (compatible) {
        field = candidate
        filterType = compatible
        break
      }
    }

    return {
      id: uuid(),
      field: field ? field.id : null,
      type: filterType ? filterType.type : null,
      value: '',
      group: filterGroupId,
      preload_values: {},
    }
  }

  static getDefaultFilterGroupConf(groupId = null, parentGroupId = null) {
    return {
      id: groupId || uuid(),
      filter_type: 'AND',
      parent_group: parentGroupId,
    }
  }

  static getDefaultColorConf(excludeColors = []) {
    return {
      id: uuid(),
      color: randomColor(excludeColors),
      operator: 'AND',
      filters: [],
      filter_groups: [],
    }
  }
}
