<template>
  <ul class="header__filter header__filter--full-width">
    <li class="header__filter-item">
      <KanbanViewStackedBy
        :table="table"
        :database="database"
        :fields="fields"
        :view="view"
        :read-only="readOnly"
      />
    </li>
    <li class="header__filter-item">
      <a
        ref="customizeLink"
        class="header__filter-link"
        @click="customizeContext.toggle(customizeLink, 'bottom', 'left', 4)"
      >
        <i class="header__filter-icon iconoir-settings"></i>
        <span class="header__filter-name">{{
          $t('kanbanViewHeader.customizeCards')
        }}</span>
      </a>
      <ViewFieldsContext
        ref="customizeContext"
        :database="database"
        :view="view"
        :fields="fields"
        :field-options="fieldOptions"
        :cover-image-field="view.card_cover_image_field"
        :allow-cover-image-field="true"
        @update-all-field-options="updateAllFieldOptions"
        @update-field-options-of-field="updateFieldOptionsOfField"
        @update-order="orderFieldOptions"
        @update-cover-image-field="updateCoverImageField"
      ></ViewFieldsContext>
    </li>
  </ul>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useStore } from 'vuex'
import { useNuxtApp } from '#imports'
import { notifyIf } from '@baserow/modules/core/utils/error'
import ViewFieldsContext from '@baserow/modules/database/components/view/ViewFieldsContext'
import KanbanViewStackedBy from '@baserow/modules/extra_views/components/kanban/KanbanViewStackedBy'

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
const customizeLink = ref(null)
const customizeContext = ref(null)

const fieldOptions = computed(
  () => store.getters[props.storePrefix + 'view/kanban/getAllFieldOptions']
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
    await store.dispatch(props.storePrefix + 'view/kanban/' + action, {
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
const updateCoverImageField = async (value) => {
  try {
    await store.dispatch('view/update', {
      view: props.view,
      values: { card_cover_image_field: value },
      readOnly: props.readOnly,
    })
  } catch (error) {
    notifyIf(error, 'view')
  }
}
</script>
