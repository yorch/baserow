import { Registerable } from '@baserow/modules/core/registry'

/**
 * An aggregation a grouped aggregate data source can compute for every bucket.
 * It has the same id as the aggregation of the backend registry, and borrows its
 * name and the fields it accepts from the aggregation of the same id of a view.
 */
export class GroupedAggregationType extends Registerable {
  get viewAggregationType() {
    return this.app.$registry.get('viewAggregation', this.getType())
  }

  getName() {
    return this.viewAggregationType.getName()
  }

  fieldIsCompatible(field) {
    return this.viewAggregationType.fieldIsCompatible(field)
  }

  getOrder() {
    return this.viewAggregationType.getOrder?.() ?? 0
  }
}

// The ids of `baserow.contrib.dashboard_charts` grouped aggregation registry.
export const GROUPED_AGGREGATION_IDS = [
  'count',
  'empty_count',
  'not_empty_count',
  'checked_count',
  'not_checked_count',
  'empty_percentage',
  'not_empty_percentage',
  'checked_percentage',
  'not_checked_percentage',
  'unique_count',
  'min',
  'max',
  'sum',
  'average',
  'median',
  'std_dev',
  'variance',
]

/**
 * Creates the type class of a grouped aggregation with the given id.
 */
const createType = (id) =>
  class extends GroupedAggregationType {
    static getType() {
      return id
    }
  }

export const groupedAggregationTypes = GROUPED_AGGREGATION_IDS.map(createType)
