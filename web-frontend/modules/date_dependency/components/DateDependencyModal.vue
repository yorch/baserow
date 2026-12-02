<template>
  <Modal ref="modal" class="date-dependency-modal" @show="onShow">
    <h2 class="box__title">
      {{ $t('dateDependencyModal.title', { tableName: table.name }) }}
    </h2>
    <p class="date-dependency-modal__description">
      {{ $t('dateDependencyModal.description') }}
    </p>
    <Alert v-if="rule && rule.is_valid === false" type="error">
      <template #title>{{
        $t('dateDependencyModal.fieldInvalidTitle')
      }}</template>
      {{ rule.error_text }}
    </Alert>
    <form @submit.prevent="save">
      <FormGroup v-if="rule" class="margin-bottom-2">
        <SwitchInput v-model="values.isActive">
          {{
            $t('dateDependencyModal.enableDateDependency', {
              tableName: table.name,
            })
          }}
        </SwitchInput>
      </FormGroup>
      <template v-if="values.isActive">
        <FormGroup
          v-for="picker in pickers"
          :key="picker.key"
          :label="picker.label"
          :helper-text="picker.hint"
          :required="picker.required"
          class="margin-bottom-2"
        >
          <Dropdown
            v-model="values[picker.key]"
            :disabled="loading"
            :show-search="false"
            :clearable="!picker.required"
            :placeholder="picker.placeholder"
          >
            <DropdownItem
              v-for="field in picker.candidates"
              :key="field.id"
              :name="field.name"
              :value="field.id"
            />
          </Dropdown>
          <a
            class="date-dependency-modal__add-field"
            @click.prevent="addField(picker)"
          >
            <i class="iconoir-plus"></i>
            {{ $t('dateDependencyModal.addNewField') }}
          </a>
        </FormGroup>
        <p v-if="sameDateField" class="date-dependency-modal__error">
          {{ $t('dateDependencyModal.sameStartEndField') }}
        </p>
      </template>
      <div class="actions">
        <div class="align-right">
          <Button
            type="primary"
            size="large"
            :loading="loading"
            :disabled="loading || !valid"
          >
            {{ $t('dateDependencyModal.save') }}
          </Button>
        </div>
      </div>
    </form>
  </Modal>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { useStore } from 'vuex'
import { useNuxtApp } from '#imports'
import { notifyIf } from '@baserow/modules/core/utils/error'
import { getNextAvailableNameInSequence } from '@baserow/modules/core/utils/string'
import FieldService from '@baserow/modules/database/services/field'
import {
  areRuleValuesValid,
  buildRulePayload,
  getDateDependencyRule,
  getFieldCandidates,
} from '@baserow/modules/date_dependency/utils/dateDependency'

const props = defineProps({
  table: { type: Object, required: true },
  database: { type: Object, required: true },
})

const store = useStore()
const { $client, $i18n } = useNuxtApp()

const modal = ref(null)
const loading = ref(false)
const fields = ref([])
const values = reactive({
  isActive: true,
  startDateFieldId: null,
  endDateFieldId: null,
  durationFieldId: null,
  linkRowFieldId: null,
})

const rule = computed(() => getDateDependencyRule(store, props.table.id))
const candidates = computed(() =>
  getFieldCandidates(fields.value, props.table.id)
)
const sameDateField = computed(
  () =>
    !!values.startDateFieldId &&
    values.startDateFieldId === values.endDateFieldId
)
const valid = computed(() => areRuleValuesValid(values) && !sameDateField.value)

const pickers = computed(() => [
  {
    key: 'startDateFieldId',
    label: $i18n.t('dateDependencyModal.startDateFieldLabel'),
    required: true,
    candidates: candidates.value.dates,
    placeholder: $i18n.t('dateDependencyModal.selectField'),
    newField: {
      name: $i18n.t('dateDependencyModal.startDateFieldLabel'),
      type: 'date',
      date_format: 'ISO',
      date_include_time: false,
    },
  },
  {
    key: 'endDateFieldId',
    label: $i18n.t('dateDependencyModal.endDateFieldLabel'),
    required: true,
    candidates: candidates.value.dates,
    placeholder: $i18n.t('dateDependencyModal.selectField'),
    newField: {
      name: $i18n.t('dateDependencyModal.endDateFieldLabel'),
      type: 'date',
      date_format: 'ISO',
      date_include_time: false,
    },
  },
  {
    key: 'durationFieldId',
    label: $i18n.t('dateDependencyModal.durationFieldLabel'),
    hint: $i18n.t('dateDependencyModal.durationFieldHint'),
    required: true,
    candidates: candidates.value.durations,
    placeholder: $i18n.t('dateDependencyModal.selectField'),
    newField: {
      name: $i18n.t('dateDependencyModal.durationFieldLabel'),
      type: 'duration',
      duration_format: 'd h',
    },
  },
  {
    key: 'linkRowFieldId',
    label: $i18n.t('dateDependencyModal.dependencyLinkrowFieldLabel'),
    hint: $i18n.t('dateDependencyModal.dependencyLinkrowFieldHint'),
    required: false,
    candidates: candidates.value.links,
    placeholder: $i18n.t('dateDependencyModal.noLinkRowField'),
    newField: {
      name: $i18n.t('dateDependencyModal.linkRowFieldTitle'),
      type: 'link_row',
      link_row_table_id: props.table.id,
      has_related_field: false,
    },
  },
])

const show = () => modal.value.show()
const hide = () => modal.value.hide()

const onShow = async () => {
  loading.value = true
  try {
    if (!store.getters['fieldRules/hasRules']({ tableId: props.table.id })) {
      await store.dispatch('fieldRules/fetchInitial', {
        tableId: props.table.id,
      })
    }
    const { data } = await FieldService($client).fetchAll(props.table.id)
    fields.value = data
    values.isActive = rule.value ? rule.value.is_active : true
    values.startDateFieldId = rule.value?.start_date_field_id || null
    values.endDateFieldId = rule.value?.end_date_field_id || null
    values.durationFieldId = rule.value?.duration_field_id || null
    values.linkRowFieldId = rule.value?.dependency_linkrow_field_id || null
  } catch (error) {
    notifyIf(error, 'fieldRule')
  } finally {
    loading.value = false
  }
}

/**
 * Creates a field that is compatible with the picker and selects it.
 */
const addField = async (picker) => {
  loading.value = true
  try {
    const name = getNextAvailableNameInSequence(
      picker.newField.name,
      fields.value.map((field) => field.name)
    )
    const { data } = await FieldService($client).create(props.table.id, {
      ...picker.newField,
      name,
    })
    fields.value = [...fields.value, data]
    values[picker.key] = data.id
    // Show the field right away if the table is the one that is being viewed.
    const selected = store.getters['table/getSelected']
    if (selected && selected.id === props.table.id) {
      await store.dispatch('field/forceCreate', {
        table: props.table,
        values: data,
        relatedFields: data.related_fields || [],
      })
    }
  } catch (error) {
    notifyIf(error, 'field')
  } finally {
    loading.value = false
  }
}

const save = async () => {
  if (!valid.value || loading.value) {
    return
  }
  loading.value = true
  try {
    const payload = buildRulePayload(values)
    if (rule.value) {
      await store.dispatch('fieldRules/updateRule', {
        tableId: props.table.id,
        ruleId: rule.value.id,
        rule: payload,
      })
    } else if (values.isActive) {
      await store.dispatch('fieldRules/addRule', {
        tableId: props.table.id,
        rule: payload,
      })
    }
    hide()
  } catch (error) {
    notifyIf(error, 'fieldRule')
  } finally {
    loading.value = false
  }
}

defineExpose({ show, hide })
</script>
