<template>
  <ul class="header__filter header__filter--full-width">
    <li class="header__filter-item">
      <a
        ref="settingsLink"
        class="header__filter-link"
        @click="settingsContext.toggle(settingsLink, 'bottom', 'left', 4)"
      >
        <i class="header__filter-icon iconoir-calendar"></i>
        <span class="header__filter-name">{{
          $t('timelineViewHeader.dateSettings')
        }}</span>
      </a>
      <Context ref="settingsContext" class="timeline-view-header__settings">
        <TimelineDateSettingsForm
          :fields="fields"
          :view="view"
          :loading="savingSettings"
          @submit="saveDateSettings"
        />
      </Context>
    </li>
    <li class="header__filter-item">
      <a
        ref="timescaleLink"
        class="header__filter-link"
        @click="timescaleContext.toggle(timescaleLink, 'bottom', 'left', 4)"
      >
        <i class="header__filter-icon iconoir-timer"></i>
        <span class="header__filter-name">{{
          $t('timelineTimescaleContext.' + view.timescale)
        }}</span>
      </a>
      <TimelineTimescaleContext
        ref="timescaleContext"
        :value="view.timescale"
        @select="saveTimescale"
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
          $t('timelineViewHeader.labels')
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
        :always-hide-rows-not-matching-search="true"
        :read-only="readOnly"
        @refresh="$emit('refresh', $event)"
      ></ViewSearch>
    </li>
  </ul>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useStore } from 'vuex'
import { useNuxtApp } from '#imports'
import { notifyIf } from '@baserow/modules/core/utils/error'
import ViewFieldsContext from '@baserow/modules/database/components/view/ViewFieldsContext'
import ViewSearch from '@baserow/modules/database/components/view/ViewSearch'
import TimelineDateSettingsForm from '@baserow/modules/extra_views/components/timeline/TimelineDateSettingsForm'
import TimelineTimescaleContext from '@baserow/modules/extra_views/components/timeline/TimelineTimescaleContext'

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
const settingsLink = ref(null)
const settingsContext = ref(null)
const timescaleLink = ref(null)
const timescaleContext = ref(null)
const labelsLink = ref(null)
const labelsContext = ref(null)
const savingSettings = ref(false)

const prefix = computed(() => props.storePrefix + 'view/timeline/')
const fieldOptions = computed(
  () => store.getters[prefix.value + 'getAllFieldOptions']
)

const updateView = async (values) => {
  try {
    await store.dispatch('view/update', {
      view: props.view,
      values,
      readOnly: props.readOnly,
    })
  } catch (error) {
    notifyIf(error, 'view')
  }
}

const saveDateSettings = async (values) => {
  savingSettings.value = true
  await updateView(values)
  savingSettings.value = false
  settingsContext.value.hide()
}
const saveTimescale = (timescale) => updateView({ timescale })

const run = async (action, payload) => {
  try {
    await store.dispatch(prefix.value + action, {
      ...payload,
      readOnly:
        props.readOnly ||
        !$hasPermission(
          'database.table.view.update_field_options',
          props.view,
          props.database.workspace.id
        ),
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
</script>
