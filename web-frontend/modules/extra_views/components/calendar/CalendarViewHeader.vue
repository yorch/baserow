<template>
  <ul class="header__filter header__filter--full-width">
    <li class="header__filter-item">
      <a
        ref="dateLink"
        class="header__filter-link"
        :class="{ 'active active--primary': dateField !== null }"
        @click="dateModal.show()"
      >
        <i class="header__filter-icon iconoir-calendar"></i>
        <span class="header__filter-name">
          {{
            dateField === null
              ? $t('calendarViewHeader.displayBy')
              : $t('calendarViewHeader.displayedBy', {
                  fieldName: dateField.name,
                })
          }}
        </span>
      </a>
      <SelectDateFieldModal
        ref="dateModal"
        :view="view"
        :fields="fields"
        :read-only="readOnly"
      />
    </li>
    <li class="header__filter-item">
      <a
        ref="labelsLink"
        class="header__filter-link"
        @click="labelsContext.toggle(labelsLink, 'bottom', 'left', 4)"
      >
        <i class="header__filter-icon iconoir-settings"></i>
        <span class="header__filter-name">{{
          $t('calendarViewHeader.labels')
        }}</span>
      </a>
      <ViewFieldsContext
        ref="labelsContext"
        :database="database"
        :view="view"
        :fields="fields"
        :field-options="fieldOptions"
        @update-all-field-options="updateAllFieldOptions"
        @update-field-options-of-field="updateFieldOptionsOfField"
        @update-order="orderFieldOptions"
      ></ViewFieldsContext>
    </li>
    <li class="header__filter-item header__filter-item--full-width">
      <ViewSearch
        :view="view"
        :fields="fields"
        :store-prefix="storePrefix"
        :always-hide-rows-not-matching-search="false"
        :read-only="readOnly"
        @refresh="$emit('refresh', $event)"
      ></ViewSearch>
    </li>
    <li v-if="dateField !== null" class="header__filter-item">
      <ViewDateSelector
        :date="selectedDate"
        @previous="move(-1)"
        @next="move(1)"
        @today="selectDate(moment.utc().startOf('day'))"
      />
    </li>
  </ul>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useStore } from 'vuex'
import { useNuxtApp } from '#imports'
import moment from '@baserow/modules/core/moment'
import { notifyIf } from '@baserow/modules/core/utils/error'
import ViewFieldsContext from '@baserow/modules/database/components/view/ViewFieldsContext'
import ViewSearch from '@baserow/modules/database/components/view/ViewSearch'
import SelectDateFieldModal from '@baserow/modules/extra_views/components/calendar/SelectDateFieldModal'
import ViewDateSelector from '@baserow/modules/extra_views/components/calendar/ViewDateSelector'

const props = defineProps({
  database: { type: Object, required: true },
  table: { type: Object, required: true },
  view: { type: Object, required: true },
  fields: { type: Array, required: true },
  readOnly: { type: Boolean, required: true },
  storePrefix: { type: String, required: true },
})
defineEmits(['refresh'])

const store = useStore()
const { $hasPermission } = useNuxtApp()
const dateLink = ref(null)
const dateModal = ref(null)
const labelsLink = ref(null)
const labelsContext = ref(null)

const prefix = computed(() => props.storePrefix + 'view/calendar/')
const dateField = computed(
  () => props.fields.find((f) => f.id === props.view.date_field) || null
)
const fieldOptions = computed(
  () => store.getters[prefix.value + 'getAllFieldOptions']
)
const selectedDate = computed(
  () => store.getters[prefix.value + 'getSelectedDate']
)

const isReadOnly = () =>
  props.readOnly ||
  !$hasPermission(
    'database.table.view.update_field_options',
    props.view,
    props.database.workspace.id
  )

const run = async (action, payload) => {
  try {
    await store.dispatch(prefix.value + action, {
      ...payload,
      readOnly: isReadOnly(),
    })
  } catch (error) {
    notifyIf(error, 'view')
  }
}
const updateAllFieldOptions = (payload) => run('updateAllFieldOptions', payload)
const updateFieldOptionsOfField = (payload) =>
  run('updateFieldOptionsOfField', payload)
const orderFieldOptions = ({ order }) =>
  run('updateFieldOptionsOrder', { order })

const selectDate = async (date) => {
  try {
    await store.dispatch(prefix.value + 'selectDate', date.toISOString())
    await store.dispatch(prefix.value + 'fetchMonthly', {
      dateTime: moment.utc(date),
      fields: props.fields,
      includeFieldOptions: false,
    })
  } catch (error) {
    notifyIf(error, 'view')
  }
}
const move = (months) =>
  selectDate(
    moment.utc(selectedDate.value).add(months, 'month').startOf('month')
  )
</script>
