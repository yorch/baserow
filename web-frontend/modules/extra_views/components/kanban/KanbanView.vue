<template>
  <div class="kanban-view">
    <div v-if="singleSelectField === null" class="kanban-view__empty">
      {{ $t('kanbanViewStakedBy.chooseField') }}
    </div>
    <div
      v-else
      class="kanban-view__stacks"
      :class="{ 'kanban-view__stacks--dragging': draggingRow !== null }"
    >
      <KanbanViewStack
        v-for="item in stackList"
        :key="'stack-' + item.stackId"
        :option="item.option"
        :stack-id="item.stackId"
        :stack="item.stack"
        :card-fields="cardFields"
        :cover-image-field="coverImageField"
        :decorations-by-place="decorationsByPlace"
        :workspace-id="database.workspace.id"
        :dragging-row-id="draggingRow ? draggingRow.id : null"
        :read-only="readOnly"
        :can-create-row="canCreateRow"
        :can-edit-stack="canUpdateField"
        @stack-enter="stackEnter"
        @card-down="cardDown"
        @card-enter="cardEnter"
        @create-row="createRowInStack"
        @edit-stack="editStack"
        @delete-stack="deleteStack"
        @fetch-more="fetchMore"
      />
      <div v-if="!readOnly && canUpdateField" class="kanban-view__add-stack">
        <a class="kanban-view__add-stack-link" @click="addStack">
          <i class="iconoir-plus"></i>
          {{ $t('kanbanView.addStack') }}
        </a>
      </div>
    </div>
    <KanbanViewOptionForm
      ref="optionForm"
      :option="editingOption"
      :loading="savingOption"
      @submit="saveOption"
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
import {
  NULL_STACK_ID,
  populateRow,
} from '@baserow/modules/extra_views/store/kanban'
import { clone } from '@baserow/modules/core/utils/object'
import KanbanViewStack from '@baserow/modules/extra_views/components/kanban/KanbanViewStack'
import KanbanViewOptionForm from '@baserow/modules/extra_views/components/kanban/KanbanViewOptionForm'

// Number of pixels the mouse must move before a mousedown becomes a drag.
const DRAG_THRESHOLD = 5

// Options API is kept here because the view relies on the shared database mixins
// (`viewDecoration` and `viewHelpers`).
export default {
  name: 'KanbanView',
  components: {
    KanbanViewStack,
    KanbanViewOptionForm,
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
      editingOption: null,
      savingOption: false,
      createInStackId: null,
      pointerDown: null,
    }
  },
  computed: {
    ...mapGetters({ row: 'rowModalNavigation/getRow' }),
    prefix() {
      return this.storePrefix + 'view/kanban/'
    },
    stacks() {
      return this.$store.getters[this.prefix + 'getStacks']
    },
    allRows() {
      return this.$store.getters[this.prefix + 'getAllRows']
    },
    draggingRow() {
      return this.$store.getters[this.prefix + 'getDraggingRow']
    },
    fieldOptions() {
      return this.$store.getters[this.prefix + 'getAllFieldOptions']
    },
    singleSelectField() {
      return (
        this.fields.find((f) => f.id === this.view.single_select_field) || null
      )
    },
    coverImageField() {
      return (
        this.fields.find((f) => f.id === this.view.card_cover_image_field) ||
        null
      )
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
    /**
     * The first stack contains the rows without value, followed by one stack per
     * select option of the field, in the order of the options.
     */
    stackList() {
      if (this.singleSelectField === null) {
        return []
      }
      const empty = { count: 0, results: [], loading: false }
      const list = [
        {
          stackId: NULL_STACK_ID,
          option: null,
          stack: this.stacks[NULL_STACK_ID] || empty,
        },
      ]
      this.singleSelectField.select_options.forEach((option) => {
        list.push({
          stackId: `${option.id}`,
          option,
          stack: this.stacks[`${option.id}`] || empty,
        })
      })
      return list
    },
    canCreateRow() {
      return (
        !this.readOnly &&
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
    canUpdateField() {
      return this.$hasPermission(
        'database.table.field.update',
        this.singleSelectField || this.table,
        this.database.workspace.id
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
  beforeUnmount() {
    this.removePointerListeners()
  },
  methods: {
    fetchMore(stackId) {
      this.$store.dispatch(this.prefix + 'fetchMore', {
        selectOptionId: stackId,
      })
    },
    populateAndEditRow(row) {
      const rowClone = populateRow(clone(row))
      this.$refs.rowEditModal.show(row.id, rowClone)
    },
    showFieldCreated({ fetchNeeded, ...context }) {
      this.fieldCreated({ fetchNeeded, ...context })
      this.showHiddenFieldsInRowModal = true
    },
    /**
     * Drag and drop. A mousedown on a card starts tracking the pointer. When the
     * pointer moves far enough the card is dragged between and within the stacks,
     * otherwise the mouseup is considered a click which opens the row modal.
     */
    cardDown(event, row) {
      if (event.button !== 0) {
        return
      }
      const canMove =
        !this.readOnly &&
        (this.$hasPermission(
          'database.table.move_row',
          this.table,
          this.database.workspace.id
        ) ||
          this.$hasPermission(
            'database.table.view.move_row',
            this.view,
            this.database.workspace.id
          ))
      this.pointerDown = {
        row,
        x: event.clientX,
        y: event.clientY,
        dragging: false,
        canMove,
      }
      document.addEventListener('mousemove', this.pointerMove)
      document.addEventListener('mouseup', this.pointerUp)
    },
    removePointerListeners() {
      document.removeEventListener('mousemove', this.pointerMove)
      document.removeEventListener('mouseup', this.pointerUp)
    },
    async pointerMove(event) {
      const down = this.pointerDown
      if (!down || down.dragging || !down.canMove) {
        return
      }
      const distance = Math.hypot(
        event.clientX - down.x,
        event.clientY - down.y
      )
      if (distance > DRAG_THRESHOLD) {
        down.dragging = true
        await this.$store.dispatch(this.prefix + 'startRowDrag', {
          row: down.row,
        })
      }
    },
    async pointerUp() {
      const down = this.pointerDown
      this.pointerDown = null
      this.removePointerListeners()
      if (!down) {
        return
      }
      if (!down.dragging) {
        this.$refs.rowEditModal.show(down.row.id)
        this.$emit('selected-row', down.row)
        return
      }
      try {
        await this.$store.dispatch(this.prefix + 'stopRowDrag', {
          table: this.table,
          view: this.view,
          fields: this.fields,
        })
      } catch (error) {
        notifyIf(error, 'row')
      }
    },
    cardEnter(row, stackId) {
      if (this.draggingRow === null || row.id === this.draggingRow.id) {
        return
      }
      this.$store.dispatch(this.prefix + 'forceMoveRowBefore', {
        row: this.draggingRow,
        targetRow: row,
        targetStackId: stackId,
      })
    },
    stackEnter(stackId) {
      if (this.draggingRow === null) {
        return
      }
      const stack = this.stacks[stackId]
      const last = stack && stack.results[stack.results.length - 1]
      // Only append to the end when the pointer enters an empty stack or leaves the
      // cards, entering a card is handled by `cardEnter`.
      if (!last || last.id !== this.draggingRow.id) {
        if (stackId !== this.stackIdOf(this.draggingRow)) {
          this.$store.dispatch(this.prefix + 'forceMoveRowTo', {
            row: this.draggingRow,
            targetStackId: stackId,
          })
        }
      }
    },
    stackIdOf(row) {
      const value = row[`field_${this.view.single_select_field}`]
      return value ? `${value.id}` : NULL_STACK_ID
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
    createRowInStack(stackId) {
      const defaults = {}
      if (stackId !== NULL_STACK_ID) {
        const option = this.singleSelectField.select_options.find(
          (o) => `${o.id}` === stackId
        )
        defaults[`field_${this.singleSelectField.id}`] = option
      }
      this.$refs.rowCreateModal.show(defaults)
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
    addStack() {
      this.editingOption = null
      this.$refs.optionForm.show()
    },
    editStack(option) {
      this.editingOption = option
      this.$nextTick(() => this.$refs.optionForm.show())
    },
    async saveOption({ value, color }) {
      this.savingOption = true
      try {
        if (this.editingOption) {
          await this.$store.dispatch(this.prefix + 'updateStack', {
            fields: this.fields,
            id: this.editingOption.id,
            values: { value, color },
          })
        } else {
          await this.$store.dispatch(this.prefix + 'createStack', {
            fields: this.fields,
            value,
            color,
          })
        }
        this.$refs.optionForm.hide()
      } catch (error) {
        notifyIf(error, 'field')
      } finally {
        this.savingOption = false
      }
    },
    async deleteStack(option) {
      try {
        await this.$store.dispatch(this.prefix + 'deleteStack', {
          fields: this.fields,
          id: option.id,
        })
        this.$emit('refresh')
      } catch (error) {
        notifyIf(error, 'field')
      }
    },
  },
}
</script>
