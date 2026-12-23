import { ViewOwnershipType } from '@baserow/modules/database/viewOwnershipTypes'
import RestrictedViewFilterContext from '@baserow/modules/rbac/components/view/RestrictedViewFilterContext'

const OWNERSHIP_TYPE_RESTRICTED = 'restricted'

export class RestrictedViewOwnershipType extends ViewOwnershipType {
  static getType() {
    return OWNERSHIP_TYPE_RESTRICTED
  }

  getName() {
    const { $i18n: i18n } = this.app
    return i18n.t('viewOwnershipType.restricted')
  }

  getDescription() {
    const { $i18n: i18n } = this.app
    return i18n.t('viewOwnershipType.restrictedDescription')
  }

  getIconClass() {
    return 'iconoir-shield-check'
  }

  getListViewTypeSort() {
    return 30
  }

  isCompatibleWithViewType(viewType) {
    const type = typeof viewType === 'string' ? viewType : viewType?.getType?.()
    return type !== 'form'
  }

  hasFullTableAccess(database, table, view) {
    return (
      this.app.$hasPermission(
        'database.table.listen_to_all',
        table,
        database.workspace.id
      ) &&
      this.app.$hasPermission(
        'database.table.view.create_filter',
        view,
        database.workspace.id
      )
    )
  }

  supportsPresenceFocus(database, table, view) {
    return this.hasFullTableAccess(database, table, view)
  }

  enhanceRealtimePagePayload(database, table, view, realtimePage) {
    if (this.hasFullTableAccess(database, table, view)) {
      return realtimePage
    }
    return {
      page: 'restricted_view',
      params: { restricted_view_id: view.id, table_id: table.id },
    }
  }

  fetchingFieldsRequiresViewId(database, table, view) {
    return !this.app.$hasPermission(
      'database.table.list_fields',
      table,
      database.workspace.id
    )
  }

  canUpdateFieldOptions(database, view) {
    return this.app.$hasPermission(
      'database.table.view.update_field_options',
      view,
      database.workspace.id
    )
  }

  getVisibleFields(view, fields, database, storePrefix = '') {
    const viewType = this.app.$registry.get('view', view.type)
    return viewType.getVisibleFieldsInOrder(this.app, fields, view, storePrefix)
  }

  getHiddenFields(view, fields, database, storePrefix = '') {
    const visibleIds = new Set(
      this.getVisibleFields(view, fields, database, storePrefix).map(
        (field) => field.id
      )
    )
    return fields.filter((field) => !visibleIds.has(field.id))
  }

  getAdhocFields(view, fields, database, storePrefix = '') {
    if (this.canUpdateFieldOptions(database, view)) {
      return fields
    }
    return this.getVisibleFields(view, fields, database, storePrefix)
  }

  getSortContextWarning(view, fields, database, storePrefix = '') {
    const hiddenIds = new Set(
      this.getHiddenFields(view, fields, database, storePrefix).map(
        (field) => field.id
      )
    )
    const usesHiddenField = (view.sortings || []).some((sort) =>
      hiddenIds.has(sort.field)
    )
    if (!usesHiddenField) {
      return null
    }
    return this.app.$i18n.t('viewSortContext.hiddenFieldWarning')
  }

  getGroupByContextWarning(view, fields, database, storePrefix = '') {
    const hiddenIds = new Set(
      this.getHiddenFields(view, fields, database, storePrefix).map(
        (field) => field.id
      )
    )
    const usesHiddenField = (view.group_bys || []).some((groupBy) =>
      hiddenIds.has(groupBy.field)
    )
    if (!usesHiddenField) {
      return null
    }
    return this.app.$i18n.t('viewGroupByContext.hiddenFieldWarning')
  }

  getDecoratorContextWarning(view, fields, database, storePrefix = '') {
    if (!this.canUpdateFieldOptions(database, view)) {
      return null
    }
    if (
      this.getHiddenFields(view, fields, database, storePrefix).length === 0
    ) {
      return null
    }
    return this.app.$i18n.t('viewDecorator.hiddenFieldWarning')
  }

  getFilterContextComponent(view, database) {
    if (
      !this.app.$hasPermission(
        'database.table.view.update_default_values',
        view,
        database.workspace.id
      )
    ) {
      return null
    }
    return RestrictedViewFilterContext
  }
}
