import { Registerable } from '@baserow/modules/core/registry'

/**
 * Base class of an overlay rendered by the timeline view on top of its rows, for
 * example the dependency arrows of a date dependency rule. Register an instance in
 * the `timelineFieldRules` namespace, keyed by the type of the field rule it
 * visualizes.
 */
export class TimelineFieldRuleType extends Registerable {
  /**
   * Must return the component rendered inside the grid of the timeline. It receives
   * the props `rule`, `view`, `database`, `fields`, `rows` and `getRowPosition`, a
   * function returning `{ left, width, top, height }` of the bar of a row id, or
   * `null` when the row isn't visible.
   */
  getTimelineFieldRuleComponent(rule, view, database) {
    return null
  }
}
