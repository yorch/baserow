import { LocalBaserowListRowsServiceType } from '@baserow/modules/integrations/localBaserow/serviceTypes'
import LocalBaserowSemanticSearchServiceForm from '@baserow/modules/semantic_search/components/LocalBaserowSemanticSearchServiceForm'

/**
 * Finds the rows of a table that best match the meaning of a search query. The
 * results are ordered by relevance, so it has no adhoc filtering, sorting or
 * searching, and the row values are found under the `row` property of every result.
 */
export class LocalBaserowSemanticSearchServiceType extends LocalBaserowListRowsServiceType {
  static getType() {
    return 'local_baserow_semantic_search'
  }

  get name() {
    return this.app.$i18n.t('serviceType.localBaserowSemanticSearch')
  }

  get description() {
    return this.app.$i18n.t('serviceType.localBaserowSemanticSearchDescription')
  }

  get icon() {
    return 'iconoir-search'
  }

  get formComponent() {
    return LocalBaserowSemanticSearchServiceForm
  }

  get adhocHeaderComponent() {
    return null
  }

  getOrder() {
    return 25
  }

  /**
   * Whether this instance can search by meaning, which depends on pgvector and the
   * embeddings service.
   */
  isAvailable() {
    return (
      this.app.$store.getters['settings/get'].semantic_search?.available ===
      true
    )
  }

  getDeactivatedReason() {
    return this.app.$i18n.t('serviceType.semanticSearchUnavailable')
  }

  getMaxResultLimit(service) {
    const instanceMax =
      this.app.$store.getters['settings/get'].semantic_search?.max_results
    const serviceMax = service?.max_results
    const limits = [instanceMax, serviceMax].filter((limit) => limit > 0)
    return limits.length > 0 ? Math.min(...limits) : null
  }

  getErrorMessage({ service, application }) {
    if (service !== undefined) {
      const inheritedError = super.getErrorMessage({ service, application })
      if (inheritedError) {
        return inheritedError
      }
      if (!service.search_query?.formula?.trim()) {
        return this.app.$i18n.t('serviceType.errorSearchQueryMissing')
      }
      return null
    }
    return super.getErrorMessage({ service, application })
  }

  /**
   * The fields that were chosen belong to the previous table, so the backend resets
   * them when the table changes. The same happens here to make the form reset.
   */
  beforeUpdate(newValues, oldValues) {
    const values = super.beforeUpdate(newValues, oldValues)
    if (
      oldValues.table_id !== null &&
      newValues.table_id !== oldValues.table_id
    ) {
      values.search_field_ids = []
      values.search_all_fields = true
      values.included_field_ids = []
      values.include_all_fields = true
    }
    return values
  }

  /**
   * @returns {object} The schema properties of the row of a result.
   */
  getRowSchemaProperties(service) {
    return this.getSchemaProperty(service, 'row')?.properties || {}
  }

  getDefaultCollectionFields(service) {
    return this.getCollectionFieldsForProperties(
      this.getRowSchemaProperties(service),
      'current_record.row'
    )
  }

  getRecordName(service, record) {
    const properties = this.getRowSchemaProperties(service)
    const primaryField = Object.values(properties).find(
      ({ metadata }) => metadata?.primary
    )
    if (!primaryField) {
      return ''
    }
    return record?.row?.[primaryField.title] ?? ''
  }

  /**
   * The field names of a row are under `row`, so the path is humanized from there.
   */
  prepareValuePath(service, path) {
    if (path.length >= 2 && path[0] === 'row') {
      const [row, field, ...rest] = path
      const properties = this.getRowSchemaProperties(service)
      const humanName =
        typeof field === 'string' && field.startsWith('field_')
          ? properties[field]?.title || field
          : field
      return [row, humanName, ...rest]
    }
    return path
  }
}
