import { DataSourceLocalBaserowTableServiceType } from '@baserow/modules/integrations/localBaserow/serviceTypes'

const OTHER_VALUES = 'OTHER_VALUES'

/**
 * Groups the rows of a table and computes summaries of every group. The widgets
 * of `dashboard_charts` draw its result.
 */
export class LocalBaserowGroupedAggregateRowsServiceType extends DataSourceLocalBaserowTableServiceType {
  static getType() {
    return 'local_baserow_grouped_aggregate_rows'
  }

  get name() {
    return this.app.$i18n.t('serviceType.localBaserowGroupedAggregateRows')
  }

  get description() {
    return this.app.$i18n.t(
      'serviceType.localBaserowGroupedAggregateRowsDescription'
    )
  }

  get icon() {
    return 'iconoir-stats-report'
  }

  returnsList(service) {
    return true
  }

  supportsPagination(service) {
    return false
  }

  getIdProperty(service, record) {
    return 'id'
  }

  getRecordIdDataType(service) {
    return 'string'
  }

  /**
   * The id of a bucket is its label, the overflow bucket has a fixed one that may
   * get a number to be unique.
   */
  getRecordNameFromId(service, recordId) {
    if (typeof recordId === 'string' && recordId.startsWith(OTHER_VALUES)) {
      const suffix = recordId.slice(OTHER_VALUES.length)
      return `${this.app.$i18n.t('chart.other')}${suffix}`
    }
    return recordId === undefined || recordId === null ? null : String(recordId)
  }

  /**
   * The results are named after the series. The schema knows which technical
   * property has which name.
   */
  getResultPropertyName(service, property) {
    const properties = service?.schema?.items?.properties || {}
    return properties[property]?.metadata?.result_name || property
  }

  getErrorMessage({ service, application }) {
    if (service !== undefined) {
      const { $i18n: i18n } = this.app
      if (!service.table_id) {
        return i18n.t('serviceType.errorNoTableSelected')
      }
      const series = service.aggregation_series || []
      if (!series.length) {
        return i18n.t('serviceType.errorNoAggregationSeriesDefined')
      }
      if (series.some((item) => !item.field_id || !item.aggregation_type)) {
        return i18n.t('serviceType.errorIncompleteAggregationSeries')
      }
      const groupBys = service.aggregation_group_bys || []
      if ([...series, ...groupBys].some((item) => item.trashed)) {
        return i18n.t('serviceType.errorTrashedAggregationField')
      }
      if ((service.filters || []).some((filter) => filter.trashed)) {
        return i18n.t('serviceType.errorFilterInError')
      }
    }
    return super.getErrorMessage({ service, application })
  }

  /**
   * Another table has other fields, so everything that refers to them goes.
   */
  beforeUpdate(newValues, oldValues) {
    if (
      oldValues.table_id !== null &&
      newValues.table_id !== undefined &&
      newValues.table_id !== oldValues.table_id
    ) {
      newValues.filters = []
      newValues.aggregation_series = []
      newValues.aggregation_group_bys = []
      newValues.aggregation_sorts = []
    }
    return newValues
  }

  getDescription(service, application) {
    return this.name
  }

  getOrder() {
    return 40
  }
}
