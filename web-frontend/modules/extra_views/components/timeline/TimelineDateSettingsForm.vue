<template>
  <form class="timeline-date-settings-form" @submit.prevent="submit">
    <p v-if="dateFields.length === 0" class="warning">
      {{ $t('timelineDateSettingsForm.noCompatibleDateFields') }}
    </p>
    <template v-else>
      <FormGroup
        :label="$t('timelineDateSettingsForm.startDateField')"
        required
      >
        <Dropdown v-model="startDateField" :disabled="loading">
          <DropdownItem
            v-for="field in dateFields"
            :key="'start-' + field.id"
            :name="fieldLabel(field)"
            :value="field.id"
          />
        </Dropdown>
      </FormGroup>
      <FormGroup :label="$t('timelineDateSettingsForm.endDateField')" required>
        <Dropdown v-model="endDateField" :disabled="loading">
          <DropdownItem
            v-for="field in dateFields"
            :key="'end-' + field.id"
            :name="fieldLabel(field)"
            :value="field.id"
          />
        </Dropdown>
      </FormGroup>
      <Alert v-if="incompatible" type="error">
        <template #title>{{
          $t('timelineDateSettingsForm.incompatibleFieldsErrorTitle')
        }}</template>
        {{ $t('timelineDateSettingsForm.incompatibleFieldsErrorMessage') }}
      </Alert>
      <div class="actions">
        <div class="align-right">
          <Button
            type="primary"
            size="large"
            :loading="loading"
            :disabled="loading || !valid"
          >
            {{ $t('timelineDateSettingsForm.save') }}
          </Button>
        </div>
      </div>
    </template>
  </form>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#imports'
import {
  dateSettinsAreValid,
  filterDateFields,
  getDateField,
} from '@baserow/modules/extra_views/utils/timeline'

const props = defineProps({
  fields: { type: Array, required: true },
  view: { type: Object, required: true },
  loading: { type: Boolean, required: false, default: false },
})
const emit = defineEmits(['submit'])

const { $registry, $i18n } = useNuxtApp()
const startDateField = ref(props.view.start_date_field)
const endDateField = ref(props.view.end_date_field)

const dateFields = computed(() => filterDateFields($registry, props.fields))
const start = computed(() =>
  getDateField($registry, props.fields, startDateField.value)
)
const end = computed(() =>
  getDateField($registry, props.fields, endDateField.value)
)
const bothSelected = computed(() => !!start.value && !!end.value)
const valid = computed(() => dateSettinsAreValid(start.value, end.value))
const incompatible = computed(() => bothSelected.value && !valid.value)

const fieldLabel = (field) =>
  field.date_include_time
    ? `${field.name} (${$i18n.t('timelineDateSettingsForm.includeTime')})`
    : `${field.name} (${$i18n.t('timelineDateSettingsForm.dateOnly')})`

const submit = () => {
  if (valid.value) {
    emit('submit', {
      start_date_field: startDateField.value,
      end_date_field: endDateField.value,
    })
  }
}
</script>
