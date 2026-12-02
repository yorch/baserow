import { Registerable } from '@baserow/modules/core/registry'
import DateDependencyFieldContextItem from '@baserow/modules/date_dependency/components/DateDependencyFieldContextItem'

/**
 * Adds "configure date dependencies" to the context menu of the fields that can be
 * used by the rule.
 */
export class DateDependencyFieldContextItemType extends Registerable {
  static getType() {
    return 'date_dependency'
  }

  getComponent() {
    return DateDependencyFieldContextItem
  }
}
