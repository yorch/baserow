<template>
  <div>
    <Alert v-if="searchableFields.length === 0" type="info-primary">
      <template #title>{{
        $t('localBaserowSemanticSearchForm.noFieldsTitle')
      }}</template>
      <p>{{ $t('localBaserowSemanticSearchForm.noFields') }}</p>
    </Alert>

    <FormGroup
      small-label
      class="margin-bottom-2"
      :label="$t('localBaserowSemanticSearchForm.searchQuery')"
      :helper-text="$t('localBaserowSemanticSearchForm.searchQueryHelper')"
      :help-icon-tooltip="
        $t('localBaserowSemanticSearchForm.searchQueryTooltip')
      "
      required
    >
      <InjectedFormulaInput
        v-model="values.search_query"
        :placeholder="
          $t('localBaserowSemanticSearchForm.searchQueryPlaceholder')
        "
      />
    </FormGroup>

    <FormGroup
      small-label
      class="margin-bottom-2"
      :label="$t('localBaserowSemanticSearchForm.fields')"
      :helper-text="$t('localBaserowSemanticSearchForm.fieldsHelper')"
      :error-message="searchFieldsGone"
    >
      <Dropdown
        :model-value="values.search_field_ids"
        multiple
        :placeholder="$t('localBaserowSemanticSearchForm.fieldsPlaceholder')"
        :disabled="searchableFields.length === 0"
        @update:model-value="chooseSearchFields"
      >
        <DropdownItem
          v-for="field in searchableFields"
          :key="field.id"
          :name="field.name"
          :value="field.id"
        />
      </Dropdown>
    </FormGroup>

    <FormGroup
      small-label
      class="margin-bottom-2"
      :label="$t('localBaserowSemanticSearchForm.includedFields')"
      :helper-text="$t('localBaserowSemanticSearchForm.includedFieldsHelper')"
      :error-message="includedFieldsGone"
    >
      <Dropdown
        :model-value="values.included_field_ids"
        multiple
        :placeholder="
          $t('localBaserowSemanticSearchForm.includedFieldsPlaceholder')
        "
        @update:model-value="chooseIncludedFields"
      >
        <DropdownItem
          v-for="field in tableFields"
          :key="field.id"
          :name="field.name"
          :value="field.id"
        />
      </Dropdown>
    </FormGroup>

    <FormGroup
      small-label
      class="margin-bottom-2"
      :label="$t('localBaserowSemanticSearchForm.maxResults')"
      :helper-text="
        $t('localBaserowSemanticSearchForm.maxResultsHelper', {
          max: maxResultLimit,
        })
      "
      :error-message="getError('max_results')"
      required
    >
      <FormInput
        v-model="validation.values.max_results.$model"
        type="number"
        :to-value="(value) => parseFloat(value)"
      />
    </FormGroup>

    <FormGroup
      small-label
      :label="$t('localBaserowSemanticSearchForm.minSimilarity')"
      :helper-text="$t('localBaserowSemanticSearchForm.minSimilarityHelper')"
      :help-icon-tooltip="
        $t('localBaserowSemanticSearchForm.minSimilarityTooltip')
      "
      :error-message="getError('min_similarity')"
    >
      <FormInput
        v-model="validation.values.min_similarity.$model"
        type="number"
        :placeholder="
          $t('localBaserowSemanticSearchForm.minSimilarityPlaceholder')
        "
        :to-value="(value) => (value === '' ? null : parseFloat(value))"
      />
    </FormGroup>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useNuxtApp } from '#app'

defineOptions({ name: 'LocalBaserowSemanticSearchSettings' })

const props = defineProps({
  // The values of the service form, which this component edits.
  values: { type: Object, required: true },
  // The fields of the table of the service.
  tableFields: { type: Array, required: true },
  // The vuelidate state of the service form.
  validation: { type: Object, required: true },
  maxResultLimit: { type: Number, required: false, default: null },
})

const { $i18n } = useNuxtApp()

const searchableFields = computed(() =>
  props.tableFields.filter(
    (field) =>
      field.semantic_search_enabled === true &&
      field.semantic_search_status !== 'incompatible'
  )
)

const hasAny = (ids, fields) =>
  ids.some((id) => fields.some((field) => field.id === id))

// A field that was chosen can be deleted or lose its setting afterwards.
const searchFieldsGone = computed(() => {
  const { search_all_fields: all, search_field_ids: ids } = props.values
  return !all && ids.length > 0 && !hasAny(ids, searchableFields.value)
    ? $i18n.t('localBaserowSemanticSearchForm.searchFieldsGone')
    : ''
})

const includedFieldsGone = computed(() => {
  const { include_all_fields: all, included_field_ids: ids } = props.values
  return !all && !hasAny(ids, props.tableFields)
    ? $i18n.t('localBaserowSemanticSearchForm.includedFieldsGone')
    : ''
})

const getError = (name) => {
  const field = props.validation.values[name]
  return field.$error ? field.$errors[0]?.$message || '' : ''
}

// Choosing nothing means all of them, which stays that way for fields that are
// created or deleted afterwards.
const chooseSearchFields = (ids) => {
  props.values.search_field_ids = ids
  props.values.search_all_fields = ids.length === 0
}

const chooseIncludedFields = (ids) => {
  props.values.included_field_ids = ids
  props.values.include_all_fields = ids.length === 0
}
</script>
