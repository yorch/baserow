<template>
  <div>
    <FormGroup
      :label="$t('semanticSearchFieldSetting.label')"
      :small-label="true"
      :horizontal="true"
      required
    >
      <div class="control__elements flex justify-content-end">
        <SwitchInput
          v-tooltip="disabledReason"
          :value="switchValue"
          :small="true"
          :disabled="switchDisabled"
          class="inline-flex"
          @input="toggle"
        ></SwitchInput>
      </div>
    </FormGroup>
    <div class="control__messages padding-top-0">
      <p
        v-if="serverError"
        class="control__messages--error field-context__inner-element-width"
      >
        {{ serverError }}
      </p>
      <p
        v-else-if="disabledReason"
        class="control__helper-text control__helper-text--warning field-context__inner-element-width"
      >
        {{ disabledReason }}
      </p>
      <p
        v-else-if="statusMessage"
        class="control__helper-text control__helper-text--warning field-context__inner-element-width"
      >
        {{ statusMessage }}
      </p>
      <p class="control__helper-text field-context__inner-element-width">
        {{ $t('semanticSearchFieldSetting.description') }}
      </p>
      <p
        v-if="isIndexing"
        class="semantic-search-field-setting__updating field-context__inner-element-width"
      >
        <span class="semantic-search-field-setting__spinner"></span>
        {{ $t('semanticSearchFieldSetting.indexing') }}
      </p>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref, toRef } from 'vue'
import { useNuxtApp } from '#app'
import { useForm } from '@baserow/modules/core/composables/useForm'

defineOptions({ name: 'SemanticSearchFieldSetting' })

const props = defineProps({
  // The values of the field form, which include the ones of the type specific form.
  fieldValues: { type: Object, required: false, default: () => ({}) },
  database: { type: Object, required: false, default: null },
  table: { type: Object, required: false, default: null },
  // The field that is updated, or the defaults of a new field.
  defaultValues: { type: Object, required: false, default: () => ({}) },
})
const emit = defineEmits(['show', 'values-changed'])

const SHOWN_ERRORS = {
  ERROR_SEMANTIC_SEARCH_NOT_AVAILABLE: 'semanticSearchFieldSetting.unavailable',
  ERROR_SEMANTIC_SEARCH_NOT_SUPPORTED:
    'semanticSearchFieldSetting.incompatible',
}

const { $store, $registry, $i18n } = useNuxtApp()

const values = reactive({ semantic_search_enabled: false })
const serverError = ref(null)

const form = useForm({
  defaultValues: toRef(props, 'defaultValues'),
  values,
  allowedValues: ['semantic_search_enabled'],
  emit,
})

const settings = computed(() => $store.getters['settings/get'])
const isAvailable = computed(
  () => settings.value?.semantic_search?.available === true
)

const wasEnabled = computed(
  () => props.defaultValues.semantic_search_enabled === true
)
const status = computed(
  () => props.defaultValues.semantic_search_status || null
)

const isTypeCompatible = computed(() => {
  const type = props.fieldValues?.type
  if (!type || !$registry.exists('semanticSearchFieldType', type)) {
    return false
  }
  return $registry
    .get('semanticSearchFieldType', type)
    .isCompatible(props.fieldValues)
})

// A field that is enabled but became incompatible keeps its setting, so that it
// continues when its value is text again.
const isKept = computed(
  () => wasEnabled.value && status.value === 'incompatible'
)
const canSubmit = computed(() => isTypeCompatible.value || isKept.value)

const disabledReason = computed(() => {
  if (!isAvailable.value && !wasEnabled.value) {
    return $i18n.t('semanticSearchFieldSetting.unavailable')
  }
  if (!canSubmit.value) {
    return $i18n.t('semanticSearchFieldSetting.incompatible')
  }
  return null
})

const switchDisabled = computed(() => {
  return (!isAvailable.value && !wasEnabled.value) || !canSubmit.value
})
const switchValue = computed(
  () => canSubmit.value && values.semantic_search_enabled
)

const isIndexing = computed(
  () =>
    wasEnabled.value &&
    values.semantic_search_enabled &&
    status.value === 'indexing'
)

const statusMessage = computed(() => {
  if (!wasEnabled.value || !values.semantic_search_enabled) {
    return null
  }
  const keys = {
    error: 'statusError',
    unavailable: 'statusUnavailable',
    incompatible: 'statusIncompatible',
  }
  const key = keys[status.value]
  return key ? $i18n.t(`semanticSearchFieldSetting.${key}`) : null
})

const toggle = (value) => {
  serverError.value = null
  values.semantic_search_enabled = value
}

// Nothing is submitted when the value isn't text, so that converting the field to
// another type disables semantic search in the backend.
const getFormValues = () => {
  if (!canSubmit.value) {
    return {}
  }
  return { semantic_search_enabled: values.semantic_search_enabled }
}
form.getFormValues = getFormValues

form.handleErrorByForm = (error) => {
  const key = SHOWN_ERRORS[error?.handler?.code]
  if (!key) {
    return false
  }
  serverError.value = $i18n.t(key)
  emit('show')
  return true
}

const reset = form.reset
form.reset = async (...args) => {
  serverError.value = null
  await reset(...args)
}
</script>
