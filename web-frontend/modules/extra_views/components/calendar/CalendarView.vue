<template>
  <div class="calendar-view">
    <div v-if="dateField === null" class="calendar-view__empty">
      <DateFieldSelectForm
        v-model="selectedDateFieldId"
        :fields="fields"
        :loading="savingDateField"
      />
      <Button
        v-if="!readOnly"
        type="primary"
        :disabled="selectedDateFieldId === null || savingDateField"
        :loading="savingDateField"
        @click="saveDateField"
      >
        {{ $t('selectDateFieldModal.save') }}
      </Button>
    </div>
    <CalendarMonth
      v-else
      :selected-date="selectedDate"
      :date-stacks="dateStacks"
      :fields="cardFields"
      :workspace-id="database.workspace.id"
      :decorations-by-place="decorationsByPlace"
      :can-create-row="canCreateRow"
      @open-row="openRow"
      @create-row="createRowOnDay"
      @fetch-more="fetchMore"
    />
    <RowCreateModal
      v-if="canCreateRow"
      ref="rowCreateModal"
      :database="database"
      :table="table"
      :view="view"
      :primary-is-sortable="true"
      :visible-fields="cardFields"
      :hidden-fields="hiddenFields"
      :show-hidden-fields="showHiddenFieldsInRowModal"
      :all-fields-in-table="fields"
      @toggle-hidden-fields-visibility="
        showHiddenFieldsInRowModal = !showHiddenFieldsInRowModal
      "
      @created="createRow"
      @order-fields="orderFields"
      @toggle-field-visibility="toggleFieldVisibility"
      @field-updated="$emit('refresh', $event)"
      @field-deleted="$emit('refresh')"
    />
    <RowEditModal
      ref="rowEditModal"
      enable-navigation
      :database="database"
      :table="table"
      :view="view"
      :all-fields-in-table="fields"
      :primary-is-sortable="true"
      :visible-fields="cardFields"
      :hidden-fields="hiddenFields"
      :rows="allRows"
      :read-only="readOnly || !canUpdateRow"
      :show-hidden-fields="showHiddenFieldsInRowModal"
      @hidden="$emit('selected-row', undefined)"
      @toggle-hidden-fields-visibility="
        showHiddenFieldsInRowModal = !showHiddenFieldsInRowModal
      "
      @update="updateValue"
      @order-fields="orderFields"
      @toggle-field-visibility="toggleFieldVisibility"
      @field-updated="$emit('refresh', $event)"
      @field-deleted="$emit('refresh')"
      @field-created="showFieldCreated"
      @navigate-previous="$emit('navigate-previous', $event)"
      @navigate-next="$emit('navigate-next', $event)"
      @refresh-row="refreshRow"
    />
  </div>
</template>

<script>
import { mapGetters } from 'vuex'
import moment from '@baserow/modules/core/moment'
import { notifyIf } from '@baserow/modules/core/utils/error'
import {
  sortFieldsByOrderAndIdFunction,
  filterVisibleFieldsFunction,
  filterHiddenFieldsFunction,
} from '@baserow/modules/database/utils/view'
import RowCreateModal from '@baserow/modules/database/components/row/RowCreateModal'
import RowEditModal from '@baserow/modules/database/components/row/RowEditModal'
import viewHelpers from '@baserow/modules/database/mixins/viewHelpers'
import viewDecoration from '@baserow/modules/database/mixins/viewDecoration'
import { populateRow } from '@baserow/modules/extra_views/store/calendar'
import { getCalendarTimeZone } from '@baserow/modules/extra_views/utils/calendar'
import { clone } from '@baserow/modules/core/utils/object'
import CalendarMonth from '@baserow/modules/extra_views/components/calendar/CalendarMonth'
import DateFieldSelectForm from '@baserow/modules/extra_views/components/calendar/DateFieldSelectForm'

// Options API is kept here because the view relies on the shared database mixins
// (`viewDecoration` and `viewHelpers`).
export default {
  name: 'CalendarView',
  components: {
    CalendarMonth,
    DateFieldSelectForm,
    RowCreateModal,
    RowEditModal,
  },
  mixins: [viewHelpers, viewDecoration],
  props: {
    fields: { type: Array, required: true },
    view: { type: Object, required: true },
    table: { type: Object, required: true },
    database: { type: Object, required: true },
    readOnly: { type: Boolean, required: true },
    storePrefix: { type: String, required: true },
  },
  emits: ['navigate-next', 'navigate-previous', 'refresh', 'selected-row'],
  data() {
    return {
      showHiddenFieldsInRowModal: false,
      selectedDateFieldId: null,
      savingDateField: false,
    }
  },
  computed: {
    ...mapGetters({ row: 'rowModalNavigation/getRow' }),
    prefix() {
      return this.storePrefix + 'view/calendar/'
    },
    dateField() {
      return this.fields.find((f) => f.id === this.view.date_field) || null
    },
    selectedDate() {
      return this.$store.getters[this.prefix + 'getSelectedDate']
    },
    dateStacks() {
      return this.$store.getters[this.prefix + 'getDateStacks']
    },
    allRows() {
      return this.$store.getters[this.prefix + 'getAllRows']
    },
    fieldOptions() {
      return this.$store.getters[this.prefix + 'getAllFieldOptions']
    },
    cardFields() {
      return this.fields
        .filter(filterVisibleFieldsFunction(this.fieldOptions))
        .sort(sortFieldsByOrderAndIdFunction(this.fieldOptions))
    },
    hiddenFields() {
      return this.fields
        .filter(filterHiddenFieldsFunction(this.fieldOptions))
        .sort(sortFieldsByOrderAndIdFunction(this.fieldOptions))
    },
    canCreateRow() {
      return (
        !this.readOnly &&
        this.dateField !== null &&
        (!this.table.data_sync || this.table.data_sync.two_way_sync) &&
        (this.$hasPermission(
          'database.table.create_row',
          this.table,
          this.database.workspace.id
        ) ||
          this.$hasPermission(
            'database.table.view.create_row',
            this.view,
            this.database.workspace.id
          ))
      )
    },
    canUpdateRow() {
      return (
        this.$hasPermission(
          'database.table.update_row',
          this.table,
          this.database.workspace.id
        ) ||
        this.$hasPermission(
          'database.table.view.update_row',
          this.view,
          this.database.workspace.id
        )
      )
    },
  },
  watch: {
    row: {
      deep: true,
      handler(row, oldRow) {
        if (!this.$refs.rowEditModal) {
          return
        }
        if (
          (oldRow === null && row !== null) ||
          (oldRow && row && oldRow.id !== row.id)
        ) {
          this.populateAndEditRow(row)
        } else if (oldRow !== null && row === null) {
          this.$refs.rowEditModal.hide(false)
        }
      },
    },
  },
  mounted() {
    if (this.row !== null) {
      this.populateAndEditRow(this.row)
    }
  },
  methods: {
    populateAndEditRow(row) {
      const rowClone = populateRow(clone(row))
      this.$refs.rowEditModal.show(row.id, rowClone)
    },
    openRow(row) {
      this.$refs.rowEditModal.show(row.id)
      this.$emit('selected-row', row)
    },
    fetchMore(day) {
      this.$store.dispatch(this.prefix + 'fetchMore', {
        date: day,
        fields: this.fields,
      })
    },
    showFieldCreated({ fetchNeeded, ...context }) {
      this.fieldCreated({ fetchNeeded, ...context })
      this.showHiddenFieldsInRowModal = true
    },
    /**
     * Opens the create modal with the date field pre-filled with the day on which the
     * plus button was clicked.
     */
    createRowOnDay(day) {
      const field = this.dateField
      let value = day
      if (field.date_include_time) {
        const timeZone = getCalendarTimeZone(
          field,
          this.$store.getters[this.prefix + 'getTimeZoneOfStore']
        )
        value = moment
          .tz(day, timeZone)
          .startOf('day')
          .add(12, 'hours')
          .toISOString()
      }
      this.$refs.rowCreateModal.show({ [`field_${field.id}`]: value })
    },
    async createRow({ row, callback }) {
      try {
        await this.$store.dispatch(this.prefix + 'createNewRow', {
          view: this.view,
          table: this.table,
          fields: this.fields,
          values: row,
        })
        callback()
      } catch (error) {
        callback(error)
      }
    },
    async updateValue({ field, row, value, oldValue }) {
      try {
        await this.$store.dispatch(this.prefix + 'updateRowValue', {
          table: this.table,
          view: this.view,
          fields: this.fields,
          row,
          field,
          value,
          oldValue,
        })
      } catch (error) {
        notifyIf(error, 'field')
      }
    },
    refreshRow(row) {
      this.$nextTick(async () => {
        try {
          await this.$store.dispatch(this.prefix + 'refreshRowFromBackend', {
            table: this.table,
            row,
          })
        } catch (error) {
          notifyIf(error, 'row')
        }
      })
    },
    async saveDateField() {
      this.savingDateField = true
      try {
        await this.$store.dispatch('view/update', {
          view: this.view,
          values: { date_field: this.selectedDateFieldId },
          readOnly: this.readOnly,
        })
      } catch (error) {
        notifyIf(error, 'view')
      } finally {
        this.savingDateField = false
      }
    },
  },
}
</script>
