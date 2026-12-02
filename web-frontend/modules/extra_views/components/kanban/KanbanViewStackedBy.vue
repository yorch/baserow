<template>
  <div>
    <a
      ref="link"
      class="header__filter-link"
      :class="{ 'active--primary active': selectedField !== null }"
      @click="context.toggle(link, 'bottom', 'left', 4)"
    >
      <i class="header__filter-icon iconoir-table-rows"></i>
      <span class="header__filter-name">
        {{
          selectedField === null
            ? $t('kanbanViewHeader.stackBy')
            : $t('kanbanViewHeader.stackedBy', {
                fieldName: selectedField.name,
              })
        }}
      </span>
    </a>
    <Context ref="context" class="kanban-view-stacked-by">
      <div class="kanban-view-stacked-by__title">
        {{ $t('kanbanViewStakedBy.title') }}
      </div>
      <ChooseSingleSelectField
        :table="table"
        :database="database"
        :view="view"
        :fields="fields"
        :read-only="readOnly"
        :loading="loading"
        :value="view.single_select_field"
        @input="update"
      >
        <p>{{ $t('kanbanViewStakedBy.chooseField') }}</p>
      </ChooseSingleSelectField>
    </Context>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useStore } from 'vuex'
import { notifyIf } from '@baserow/modules/core/utils/error'
import ChooseSingleSelectField from '@baserow/modules/database/components/field/ChooseSingleSelectField'

const props = defineProps({
  fields: { type: Array, required: true },
  view: { type: Object, required: true },
  readOnly: { type: Boolean, required: false, default: false },
  table: { type: Object, required: true },
  database: { type: Object, required: true },
})

const store = useStore()
const link = ref(null)
const context = ref(null)
const loading = ref(false)

const selectedField = computed(
  () =>
    props.fields.find((f) => f.id === props.view.single_select_field) || null
)

const update = async (fieldId) => {
  loading.value = true
  try {
    await store.dispatch('view/update', {
      view: props.view,
      values: { single_select_field: fieldId },
      readOnly: props.readOnly,
    })
  } catch (error) {
    notifyIf(error, 'view')
  } finally {
    loading.value = false
  }
}
</script>
