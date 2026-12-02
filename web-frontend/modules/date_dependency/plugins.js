import { BaserowPlugin } from '@baserow/modules/core/plugins'
import DateDependencyTableMenuItem from '@baserow/modules/date_dependency/components/DateDependencyTableMenuItem'
import DateDependencyViewMenuItem from '@baserow/modules/date_dependency/components/DateDependencyViewMenuItem'
import DateDependencyFieldTypeIcon from '@baserow/modules/date_dependency/components/DateDependencyFieldTypeIcon'

export class DateDependencyPlugin extends BaserowPlugin {
  static getType() {
    return 'date_dependency'
  }

  /** The item of the context menu of a table in the sidebar. */
  getAdditionalApplicationChildContextComponents(workspace, application, item) {
    return item && item.id && application.type === 'database'
      ? [DateDependencyTableMenuItem]
      : []
  }

  /** The item of the context menu of a view. */
  getAdditionalViewContextComponents(workspace, table, view) {
    return [DateDependencyViewMenuItem]
  }

  /** The icon in the header of the fields used by the rule in a grid view. */
  getGridViewFieldTypeIconsBefore(workspace, view, field) {
    return [DateDependencyFieldTypeIcon]
  }
}
