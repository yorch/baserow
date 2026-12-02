<template>
  <form class="data-sync-fields-form" @submit.prevent="submit()">
    <p class="margin-bottom-2 margin-top-3">
      {{ $t('localBaserowTableDataSync.description') }}
    </p>
    <FormGroup
      small-label
      required
      :label="$t('localBaserowTableDataSync.database')"
      class="margin-bottom-2"
    >
      <Dropdown
        :model-value="databaseId"
        :disabled="disabled"
        size="large"
        @update:model-value="selectDatabase"
      >
        <DropdownItem
          v-for="database in databases"
          :key="database.id"
          :name="database.name"
          :value="database.id"
        />
      </Dropdown>
    </FormGroup>
    <FormGroup
      small-label
      required
      :error="fieldHasErrors('source_table_id')"
      :label="$t('localBaserowTableDataSync.table')"
      class="margin-bottom-2"
    >
      <Dropdown
        v-model="values.source_table_id"
        :disabled="disabled || tables.length === 0"
        :error="fieldHasErrors('source_table_id')"
        size="large"
        @update:model-value="selectTable"
      >
        <DropdownItem
          v-for="table in tables"
          :key="table.id"
          :name="table.name"
          :value="table.id"
        />
      </Dropdown>
      <template #error>{{ getFirstErrorMessage('source_table_id') }}</template>
    </FormGroup>
    <FormGroup
      small-label
      :label="$t('localBaserowTableDataSync.view')"
      :helper-text="$t('localBaserowTableDataSync.viewHelp')"
      class="margin-bottom-2"
    >
      <Dropdown
        v-model="values.source_table_view_id"
        :disabled="disabled || !values.source_table_id || viewsLoading"
        size="large"
      >
        <DropdownItem
          :name="$t('localBaserowTableDataSync.noView')"
          :value="null"
        />
        <DropdownItem
          v-for="view in views"
          :key="view.id"
          :name="view.name"
          :value="view.id"
        />
      </Dropdown>
    </FormGroup>
  </form>
</template>

<script setup>
import {
  computed,
  getCurrentInstance,
  onMounted,
  reactive,
  ref,
  toRef,
} from 'vue'
import { useVuelidate } from '@vuelidate/core'
import { helpers, required } from '@vuelidate/validators'
import { useForm } from '@baserow/modules/core/composables/useForm'
import ViewService from '@baserow/modules/database/services/view'

defineOptions({ name: 'LocalBaserowTableDataSync' })

const props = defineProps({
  update: { type: Boolean, required: false, default: false },
  disabled: { type: Boolean, required: false, default: false },
  defaultValues: { type: Object, required: false, default: () => ({}) },
})
const emit = defineEmits(['submitted', 'values-changed'])

const { proxy } = getCurrentInstance()

const values = reactive({
  source_table_id: null,
  source_table_view_id: null,
})
const databaseId = ref(null)
const views = ref([])
const viewsLoading = ref(false)

const databases = computed(() =>
  proxy.$store.getters['application/getAll'].filter(
    (application) => application.type === 'database'
  )
)
const tables = computed(
  () => databases.value.find((db) => db.id === databaseId.value)?.tables || []
)

const rules = computed(() => ({
  values: {
    source_table_id: {
      required: helpers.withMessage(proxy.$t('error.requiredField'), required),
    },
  },
}))
const v$ = useVuelidate(rules, { values }, { $lazy: true })

const form = useForm({
  defaultValues: toRef(props, 'defaultValues'),
  values,
  allowedValues: ['source_table_id', 'source_table_view_id'],
  emit,
  v$,
})
const { submit, fieldHasErrors, getFirstErrorMessage } = form

const fetchViews = async (tableId) => {
  views.value = []
  if (!tableId) {
    return
  }
  viewsLoading.value = true
  try {
    const { data } = await ViewService(proxy.$client).fetchAll(tableId)
    views.value = data
  } catch {
    views.value = []
  } finally {
    viewsLoading.value = false
  }
}

const selectDatabase = (id) => {
  databaseId.value = id
  values.source_table_id = null
  values.source_table_view_id = null
  views.value = []
}

const selectTable = (tableId) => {
  // The view belongs to the previously selected table, so it must be cleared.
  values.source_table_view_id = null
  fetchViews(tableId)
}

onMounted(async () => {
  // Restores the cascading dropdowns when editing an existing data sync.
  const tableId = values.source_table_id
  if (tableId) {
    const database = databases.value.find((db) =>
      (db.tables || []).some((table) => table.id === tableId)
    )
    databaseId.value = database?.id ?? null
    const viewId = values.source_table_view_id
    await fetchViews(tableId)
    values.source_table_view_id = viewId
  }
})

defineExpose(form)
</script>
