import {
  ViewType,
  BaseBufferedRowViewTypeMixin,
} from '@baserow/modules/database/viewTypes'
import { FileFieldType } from '@baserow/modules/database/fieldTypes'
import {
  isAdhocFiltering,
  maxPossibleOrderValue,
} from '@baserow/modules/database/utils/view'
import { waitFor } from '@baserow/modules/core/utils/queue'
import { RefreshCancelledError } from '@baserow/modules/core/errors'
import KanbanView from '@baserow/modules/extra_views/components/kanban/KanbanView'
import KanbanViewHeader from '@baserow/modules/extra_views/components/kanban/KanbanViewHeader'
import CalendarView from '@baserow/modules/extra_views/components/calendar/CalendarView'
import CalendarViewHeader from '@baserow/modules/extra_views/components/calendar/CalendarViewHeader'
import CalendarCreateIcalSharedViewLink from '@baserow/modules/extra_views/components/calendar/CalendarCreateIcalSharedViewLink'
import CalendarSharingIcalSlugSection from '@baserow/modules/extra_views/components/calendar/CalendarSharingIcalSlugSection'
import TimelineView from '@baserow/modules/extra_views/components/timeline/TimelineView'
import TimelineViewHeader from '@baserow/modules/extra_views/components/timeline/TimelineViewHeader'
import {
  dateSettinsAreValid,
  getDateField,
} from '@baserow/modules/extra_views/utils/timeline'

/**
 * Behaviour shared by the views that keep their rows grouped (stacks per select
 * option or per day) in a dedicated store. The realtime row events are forwarded to
 * the store of the view when the table of the event is the table of the view.
 */
const GroupedRowsViewTypeMixin = (Base) =>
  class extends Base {
    getDefaultFieldOptionValues() {
      // Must be the same as the defaults of the backend field options models.
      return { hidden: true, order: maxPossibleOrderValue }
    }

    canShare() {
      return true
    }

    canShowRowModal() {
      return true
    }

    async fieldOptionsUpdated({ store }, view, fieldOptions, storePrefix) {
      await store.dispatch(
        `${storePrefix}view/${this.getType()}/forceUpdateAllFieldOptions`,
        fieldOptions,
        { root: true }
      )
    }

    async rowCreated(
      { store },
      tableId,
      fields,
      values,
      metadata,
      storePrefix = ''
    ) {
      if (this.isCurrentView(store, tableId)) {
        await store.dispatch(
          `${storePrefix}view/${this.getType()}/createdNewRow`,
          { view: store.getters['view/getSelected'], fields, values }
        )
      }
    }

    async rowUpdated(
      { store },
      tableId,
      fields,
      row,
      values,
      metadata,
      updatedFieldIds,
      storePrefix = ''
    ) {
      if (!this.isCurrentView(store, tableId)) {
        return
      }
      try {
        // The realtime update can arrive before the created row has an id.
        await waitFor(
          () =>
            !store.getters[`${storePrefix}view/${this.getType()}/getCreating`]
        )
      } catch (error) {
        // Continue with the update when the timeout is reached.
      }
      await store.dispatch(
        `${storePrefix}view/${this.getType()}/updatedExistingRow`,
        { view: store.getters['view/getSelected'], fields, row, values }
      )
    }

    async rowDeleted({ store }, tableId, fields, row, storePrefix = '') {
      if (this.isCurrentView(store, tableId)) {
        await store.dispatch(
          `${storePrefix}view/${this.getType()}/deletedExistingRow`,
          { view: store.getters['view/getSelected'], fields, row }
        )
      }
    }

    async afterFieldCreated(
      { dispatch },
      table,
      field,
      fieldType,
      storePrefix = ''
    ) {
      const prefix = `${storePrefix}view/${this.getType()}`
      await dispatch(
        `${prefix}/addField`,
        { field, value: fieldType.getDefaultValue(field) },
        { root: true }
      )
      await dispatch(
        `${prefix}/setFieldOptionsOfField`,
        { field, values: this.getDefaultFieldOptionValues() },
        { root: true }
      )
    }

    async afterFieldDeleted({ dispatch }, field, fieldType, storePrefix = '') {
      await dispatch(
        `${storePrefix}view/${this.getType()}/forceDeleteFieldOptions`,
        field.id,
        { root: true }
      )
    }
  }

export class KanbanViewType extends GroupedRowsViewTypeMixin(ViewType) {
  static getType() {
    return 'kanban'
  }

  getIconClass() {
    return 'baserow-icon-kanban'
  }

  getColorClass() {
    return 'color-success'
  }

  getName() {
    const { $i18n: i18n } = this.app
    return i18n.t('extraViews.kanban')
  }

  getHeaderComponent() {
    return KanbanViewHeader
  }

  getComponent() {
    return KanbanView
  }

  getPublicRoute() {
    return 'database-public-kanban-view'
  }

  getAlwaysVisibleFieldIds(view) {
    return [view.single_select_field, view.card_cover_image_field]
  }

  async fetch({ store }, database, view, fields, storePrefix = '') {
    if (view.single_select_field === null) {
      await store.dispatch(`${storePrefix}view/kanban/reset`)
      return
    }
    const isPublic = store.getters[storePrefix + 'view/public/getIsPublic']
    const adhocFiltering = isAdhocFiltering(
      this.app,
      database.workspace,
      view,
      isPublic
    )
    await store.dispatch(`${storePrefix}view/kanban/fetchInitial`, {
      kanbanId: view.id,
      singleSelectFieldId: view.single_select_field,
      adhocFiltering,
      adhocSorting: false,
    })
  }

  async refresh(
    { store },
    database,
    view,
    fields,
    storePrefix = '',
    includeFieldOptions = false,
    sourceEvent = null
  ) {
    if (view.single_select_field === null) {
      await store.dispatch(`${storePrefix}view/kanban/reset`)
      return
    }
    const isPublic = store.getters[storePrefix + 'view/public/getIsPublic']
    const adhocFiltering = isAdhocFiltering(
      this.app,
      database.workspace,
      view,
      isPublic
    )
    try {
      await store.dispatch(`${storePrefix}view/kanban/fetchInitial`, {
        kanbanId: view.id,
        singleSelectFieldId: view.single_select_field,
        adhocFiltering,
        adhocSorting: false,
      })
    } catch (error) {
      if (error instanceof RefreshCancelledError) {
        throw error
      }
      if (
        error?.handler?.code === 'ERROR_KANBAN_VIEW_HAS_NO_SINGLE_SELECT_FIELD'
      ) {
        await store.dispatch(`${storePrefix}view/kanban/reset`)
        return
      }
      throw error
    }
  }

  /**
   * The stacks change when the single select field is replaced.
   */
  updated(context, view, oldView) {
    return view.single_select_field !== oldView.single_select_field
  }

  async afterFieldUpdated(
    context,
    field,
    oldField,
    fieldType,
    storePrefix = ''
  ) {
    const { dispatch, rootGetters } = context
    const selectType = 'single_select'
    if (oldField.type === selectType && field.type !== selectType) {
      this._setFieldToNull(context, field, 'single_select_field')
    }
    if (
      oldField.type === FileFieldType.getType() &&
      field.type !== oldField.type
    ) {
      this._setFieldToNull(
        { dispatch, rootGetters },
        field,
        'card_cover_image_field'
      )
    }
  }

  async afterFieldDeleted(context, field, fieldType, storePrefix = '') {
    this._setFieldToNull(context, field, 'single_select_field')
    this._setFieldToNull(context, field, 'card_cover_image_field')
    await context.dispatch(
      `${storePrefix}view/kanban/forceDeleteFieldOptions`,
      field.id,
      { root: true }
    )
  }
}

export class CalendarViewType extends GroupedRowsViewTypeMixin(ViewType) {
  static getType() {
    return 'calendar'
  }

  getIconClass() {
    return 'baserow-icon-calendar'
  }

  getColorClass() {
    return 'color-success'
  }

  getName() {
    const { $i18n: i18n } = this.app
    return i18n.t('extraViews.calendar')
  }

  canSort() {
    return false
  }

  getHeaderComponent() {
    return CalendarViewHeader
  }

  getComponent() {
    return CalendarView
  }

  getPublicRoute() {
    return 'database-public-calendar-view'
  }

  getAlwaysVisibleFieldIds(view) {
    return [view.date_field]
  }

  populate(view) {
    view.createShareViewText = this.getSharedViewText()
    return view
  }

  isShared(view) {
    return !!view.public || !!view.ical_public
  }

  getSharedViewText() {
    return this.app.$i18n.t('calendarViewType.sharedViewText')
  }

  getAdditionalCreateShareLinkOptions() {
    return [CalendarCreateIcalSharedViewLink]
  }

  getAdditionalDisableSharedLinkOptions() {
    return [CalendarCreateIcalSharedViewLink]
  }

  getAdditionalSharingSections() {
    return [CalendarSharingIcalSlugSection]
  }

  _getAdhocFiltering(store, database, view, storePrefix) {
    const isPublic = store.getters[storePrefix + 'view/public/getIsPublic']
    return isAdhocFiltering(this.app, database.workspace, view, isPublic)
  }

  async fetch({ store }, database, view, fields, storePrefix = '') {
    await store.dispatch(`${storePrefix}view/calendar/resetAndFetchInitial`, {
      calendarId: view.id,
      dateFieldId: view.date_field,
      fields,
      adhocFiltering: this._getAdhocFiltering(
        store,
        database,
        view,
        storePrefix
      ),
    })
  }

  async refresh(
    { store },
    database,
    view,
    fields,
    storePrefix = '',
    includeFieldOptions = false,
    sourceEvent = null
  ) {
    // Updating or deleting the date field is handled in the `afterField*` hooks.
    if (
      sourceEvent &&
      ['field_updated', 'field_deleted'].includes(sourceEvent.type) &&
      (sourceEvent.field_id === view.date_field ||
        sourceEvent.field?.id === view.date_field)
    ) {
      return
    }
    try {
      await store.dispatch(
        `${storePrefix}view/calendar/refreshAndFetchInitial`,
        {
          calendarId: view.id,
          dateFieldId: view.date_field,
          fields,
          adhocFiltering: this._getAdhocFiltering(
            store,
            database,
            view,
            storePrefix
          ),
          includeFieldOptions,
        }
      )
    } catch (error) {
      if (error?.handler?.code === 'ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD') {
        await store.dispatch(`${storePrefix}view/calendar/reset`)
        return
      }
      throw error
    }
  }

  updated(context, view, oldView) {
    return view.date_field !== oldView.date_field
  }

  async afterFieldUpdated(
    context,
    field,
    oldField,
    fieldType,
    storePrefix = ''
  ) {
    const { rootGetters, dispatch } = context
    const calendarState =
      rootGetters[`${storePrefix}view/calendar/getDateFieldId`]
    if (field.id !== calendarState) {
      return
    }
    if (!fieldType.canRepresentDate(field)) {
      this._setFieldToNull(context, field, 'date_field')
      await dispatch(`${storePrefix}view/calendar/reset`, null, { root: true })
      return
    }
    const view = rootGetters['view/getSelected']
    const fields = rootGetters['field/getAll']
    await dispatch(
      `${storePrefix}view/calendar/refreshAndFetchInitial`,
      {
        calendarId: view.id,
        dateFieldId: view.date_field,
        fields,
        adhocFiltering:
          rootGetters[`${storePrefix}view/calendar/getAdhocFiltering`],
      },
      { root: true }
    )
  }

  async afterFieldDeleted(context, field, fieldType, storePrefix = '') {
    const { rootGetters, dispatch } = context
    if (
      rootGetters[`${storePrefix}view/calendar/getDateFieldId`] === field.id
    ) {
      this._setFieldToNull(context, field, 'date_field')
      await dispatch(`${storePrefix}view/calendar/reset`, null, { root: true })
    }
    await dispatch(
      `${storePrefix}view/calendar/forceDeleteFieldOptions`,
      field.id,
      { root: true }
    )
  }
}

export class TimelineViewType extends BaseBufferedRowViewTypeMixin(ViewType) {
  static getType() {
    return 'timeline'
  }

  getIconClass() {
    return 'baserow-icon-timeline'
  }

  getColorClass() {
    return 'color-error'
  }

  getName() {
    const { $i18n: i18n } = this.app
    return i18n.t('extraViews.timeline')
  }

  getHeaderComponent() {
    return TimelineViewHeader
  }

  getComponent() {
    return TimelineView
  }

  canShare() {
    return true
  }

  canShowRowModal() {
    return true
  }

  getPublicRoute() {
    return 'database-public-timeline-view'
  }

  getAlwaysVisibleFieldIds(view) {
    return [view.start_date_field, view.end_date_field]
  }

  getDefaultFieldOptionValues() {
    return { hidden: true, order: maxPossibleOrderValue }
  }

  /**
   * Rows can only be fetched when both date fields exist and are compatible.
   */
  canFetch(context, database, view, fields) {
    const registry = this.app.$registry
    const start = getDateField(registry, fields, view.start_date_field)
    const end = getDateField(registry, fields, view.end_date_field)
    return dateSettinsAreValid(start, end)
  }

  async afterFieldUpdated(
    context,
    field,
    oldField,
    fieldType,
    storePrefix = ''
  ) {
    if (!fieldType.canRepresentDate(field)) {
      this._setFieldToNull(context, field, 'start_date_field')
      this._setFieldToNull(context, field, 'end_date_field')
    }
  }

  async afterFieldDeleted(context, field, fieldType, storePrefix = '') {
    this._setFieldToNull(context, field, 'start_date_field')
    this._setFieldToNull(context, field, 'end_date_field')
    await context.dispatch(
      `${storePrefix}view/timeline/forceDeleteFieldOptions`,
      field.id,
      { root: true }
    )
  }
}
