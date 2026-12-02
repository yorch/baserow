import { TimelineFieldRuleType } from '@baserow/modules/extra_views/timelineFieldRuleType'
import DateDependencyConnection from '@baserow/modules/date_dependency/components/DateDependencyConnection'
import {
  DATE_DEPENDENCY_RULE_TYPE,
  READ_FIELD_RULES_OPERATION,
} from '@baserow/modules/date_dependency/utils/dateDependency'

/**
 * Draws the dependency arrows between the bars of the timeline.
 */
export class DateDependencyTimelineFieldRuleType extends TimelineFieldRuleType {
  static getType() {
    return DATE_DEPENDENCY_RULE_TYPE
  }

  getTimelineFieldRuleComponent(rule, view, database) {
    const { $hasPermission } = this.app
    if (
      !rule.dependency_linkrow_field_id ||
      !$hasPermission(
        READ_FIELD_RULES_OPERATION,
        { id: view.table_id },
        database.workspace.id
      )
    ) {
      return null
    }
    return DateDependencyConnection
  }
}
