<template>
  <div class="timeline-view">
    <div v-if="!datesValid" class="timeline-view__init">
      <h3 class="timeline-view__init-title">
        {{ $t('initTimelineViewSettings.settings') }}
      </h3>
      <TimelineDateSettingsForm
        :fields="fields"
        :view="view"
        :loading="savingSettings"
        @submit="saveDateSettings"
      />
    </div>
    <template v-else>
      <div class="timeline-view__toolbar">
        <ViewDateSelector
          :date="selectedDate"
          :format="dateFormat"
          @previous="move(-1)"
          @next="move(1)"
          @today="selectedDate = today()"
        />
      </div>
      <TimelineGrid
        :rows="rows"
        :fields="fields"
        :view="view"
        :database="database"
        :start-field="startField"
        :end-field="endField"
        :range="range"
        :timescale="view.timescale"
        :read-only="readOnly || !canUpdateRow"
        :store-prefix="storePrefix"
        @change="changeDates"
        @open-row="openRow"
        @fetch-more="fetchMore"
      />
      <ButtonFloating
        v-if="canCreateRow"
        icon="iconoir-plus"
        position="absolute"
        @click="rowCreateModal.show()"
      />
    </template>
    <RowCreateModal
      v-if="canCreateRow"
      ref="rowCreateModal"
      :database="database"
      :table="table"
      :view="view"
      :primary-is-sortable="true"
      :visible-fields="visibleFields"
      :hidden-fields="hiddenFields"
      :show-hidden-fields="showHiddenFields"
      :all-fields-in-table="fields"
      @toggle-hidden-fields-visibility="showHiddenFields = !showHiddenFields"
      @created="createRow"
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
      :visible-fields="visibleFields"
      :hidden-fields="hiddenFields"
      :rows="rows"
      :read-only="readOnly || !canUpdateRow"
      :show-hidden-fields="showHiddenFields"
      @hidden="$emit('selected-row', undefined)"
      @toggle-hidden-fields-visibility="showHiddenFields = !showHiddenFields"
      @update="updateValue"
      @field-updated="$emit('refresh', $event)"
      @field-deleted="$emit('refresh')"
      @navigate-previous="$emit('navigate-previous', $event)"
      @navigate-next="$emit('navigate-next', $event)"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useStore } from 'vuex'
import { useNuxtApp } from '#imports'
import moment from '@baserow/modules/core/moment'
import { notifyIf } from '@baserow/modules/core/utils/error'
import {
  sortFieldsByOrderAndIdFunction,
  filterVisibleFieldsFunction,
  filterHiddenFieldsFunction,
} from '@baserow/modules/database/utils/view'
import RowCreateModal from '@baserow/modules/database/components/row/RowCreateModal'
import RowEditModal from '@baserow/modules/database/components/row/RowEditModal'
import {
  getDateField,
  dateSettinsAreValid,
  getTimelineRange,
  shiftTimelineDate,
  shiftDateValue,
} from '@baserow/modules/extra_views/utils/timeline'
import TimelineDateSettingsForm from '@baserow/modules/extra_views/components/timeline/TimelineDateSettingsForm'
import TimelineGrid from '@baserow/modules/extra_views/components/timeline/TimelineGrid'
import ViewDateSelector from '@baserow/modules/extra_views/components/calendar/ViewDateSelector'

const PAGE_SIZE = 60

const props = defineProps({
  fields: { type: Array, required: true },
  view: { type: Object, required: true },
  table: { type: Object, required: true },
  database: { type: Object, required: true },
  readOnly: { type: Boolean, required: true },
  storePrefix: { type: String, required: true },
})
const emit = defineEmits([
  'navigate-next',
  'navigate-previous',
  'refresh',
  'selected-row',
])

const store = useStore()
const { $registry, $hasPermission } = useNuxtApp()

const rowCreateModal = ref(null)
const rowEditModal = ref(null)
const showHiddenFields = ref(false)
const savingSettings = ref(false)
const requestedEnd = ref(PAGE_SIZE)
const today = () => moment.utc().startOf('day').toISOString()
const selectedDate = ref(today())

const prefix = computed(() => props.storePrefix + 'view/timeline/')
const startField = computed(() =>
  getDateField($registry, props.fields, props.view.start_date_field)
)
const endField = computed(() =>
  getDateField($registry, props.fields, props.view.end_date_field)
)
const datesValid = computed(() =>
  dateSettinsAreValid(startField.value, endField.value)
)
const range = computed(() =>
  getTimelineRange(selectedDate.value, props.view.timescale)
)
const dateFormat = computed(
  () =>
    ({ day: 'LL', week: 'LL', month: 'MMMM YYYY', year: 'YYYY' })[
      props.view.timescale
    ]
)
const fieldOptions = computed(
  () => store.getters[prefix.value + 'getAllFieldOptions']
)
const rows = computed(() =>
  store.getters[prefix.value + 'getRows'].filter((row) => row && row.id)
)
const visibleFields = computed(() =>
  props.fields
    .filter(filterVisibleFieldsFunction(fieldOptions.value))
    .sort(sortFieldsByOrderAndIdFunction(fieldOptions.value))
)
const hiddenFields = computed(() =>
  props.fields
    .filter(filterHiddenFieldsFunction(fieldOptions.value))
    .sort(sortFieldsByOrderAndIdFunction(fieldOptions.value))
)
const canCreateRow = computed(
  () =>
    !props.readOnly &&
    datesValid.value &&
    (!props.table.data_sync || props.table.data_sync.two_way_sync) &&
    ($hasPermission(
      'database.table.create_row',
      props.table,
      props.database.workspace.id
    ) ||
      $hasPermission(
        'database.table.view.create_row',
        props.view,
        props.database.workspace.id
      ))
)
const canUpdateRow = computed(
  () =>
    $hasPermission(
      'database.table.update_row',
      props.table,
      props.database.workspace.id
    ) ||
    $hasPermission(
      'database.table.view.update_row',
      props.view,
      props.database.workspace.id
    )
)

const fetchRange = (endIndex) =>
  store.dispatch(prefix.value + 'fetchMissingRowsInNewRange', {
    startIndex: 0,
    endIndex,
  })
const fetchMore = () => {
  requestedEnd.value += PAGE_SIZE
  fetchRange(requestedEnd.value)
}
onMounted(() => {
  if (datesValid.value) {
    fetchRange(requestedEnd.value)
  }
})
watch(datesValid, (valid) => valid && fetchRange(requestedEnd.value))

const move = (direction) => {
  selectedDate.value = shiftTimelineDate(
    selectedDate.value,
    props.view.timescale,
    direction
  )
}

const saveDateSettings = async (values) => {
  savingSettings.value = true
  try {
    await store.dispatch('view/update', {
      view: props.view,
      values,
      readOnly: props.readOnly,
    })
    emit('refresh')
  } catch (error) {
    notifyIf(error, 'view')
  } finally {
    savingSettings.value = false
  }
}

const openRow = (row) => {
  rowEditModal.value.show(row.id)
  emit('selected-row', row)
}

const createRow = async ({ row, callback }) => {
  try {
    await store.dispatch(prefix.value + 'createNewRow', {
      view: props.view,
      table: props.table,
      fields: props.fields,
      values: row,
    })
    callback()
  } catch (error) {
    callback(error)
  }
}

const updateValue = async ({ field, row, value, oldValue }) => {
  try {
    await store.dispatch(prefix.value + 'updateRowValue', {
      table: props.table,
      view: props.view,
      fields: props.fields,
      row,
      field,
      value,
      oldValue,
    })
  } catch (error) {
    notifyIf(error, 'field')
  }
}

/**
 * Called when a bar is moved or resized. Moving shifts both dates, resizing shifts
 * only the start or the end date.
 */
const changeDates = async ({ row, mode, steps, unit }) => {
  const includeTime = !!startField.value.date_include_time
  const startKey = `field_${startField.value.id}`
  const endKey = `field_${endField.value.id}`
  const values = {}
  const oldValues = {}
  if (mode === 'move' || mode === 'start') {
    values[startField.value.id] = shiftDateValue(
      row[startKey],
      steps,
      unit,
      includeTime
    )
    oldValues[startField.value.id] = row[startKey]
  }
  if (mode === 'move' || mode === 'end') {
    values[endField.value.id] = shiftDateValue(
      row[endKey],
      steps,
      unit,
      includeTime
    )
    oldValues[endField.value.id] = row[endKey]
  }
  try {
    await store.dispatch(prefix.value + 'updateRowValues', {
      table: props.table,
      view: props.view,
      row,
      fields: props.fields,
      values,
      oldValues,
    })
  } catch (error) {
    notifyIf(error, 'row')
  }
}
</script>
