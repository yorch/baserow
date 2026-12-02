import { Registerable } from '@baserow/modules/core/registry'

/**
 * Turns the value of the field a chart is grouped by into the label of a bucket.
 */
export class ChartFieldFormattingType extends Registerable {
  /**
   * @param {*} value The value of the group in the result row.
   * @param {object} field The field the chart is grouped by.
   * @param {object} context `{ $t }`
   */
  format(value, field, { $t }) {
    return String(value)
  }
}

const optionValue = (option) => option?.value ?? option?.name ?? String(option)

export class SingleSelectChartFieldFormattingType extends ChartFieldFormattingType {
  static getType() {
    return 'single_select'
  }

  format(value, field, context) {
    if (value && typeof value === 'object') {
      return optionValue(value)
    }
    const option = (field.select_options || []).find(({ id }) => id === value)
    return option ? option.value : String(value)
  }
}

export class MultipleSelectChartFieldFormattingType extends ChartFieldFormattingType {
  static getType() {
    return 'multiple_select'
  }

  format(value, field, { $t }) {
    const items = Array.isArray(value) ? value : [value]
    if (!items.length) {
      return $t('chart.empty')
    }
    return items
      .map((item) => {
        if (item && typeof item === 'object') {
          return optionValue(item)
        }
        const option = (field.select_options || []).find(
          ({ id }) => id === item
        )
        return option ? option.value : String(item)
      })
      .join(', ')
  }
}
