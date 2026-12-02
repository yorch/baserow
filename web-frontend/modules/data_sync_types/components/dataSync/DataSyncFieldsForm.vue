<template>
  <form class="data-sync-fields-form" @submit.prevent="submit()">
    <p v-if="description" class="margin-bottom-2 margin-top-3">
      {{ description }}
    </p>
    <template v-for="field in visibleFields" :key="field.name">
      <FormGroup
        :error="fieldHasErrors(field.name)"
        :required="isRequired(field)"
        small-label
        :label="field.label"
        :protected-edit="update && !!field.secret"
        class="margin-bottom-2"
        @enabled-protected-edit="values[field.name] = ''"
        @disable-protected-edit="values[field.name] = undefined"
      >
        <Dropdown
          v-if="field.options"
          v-model="values[field.name]"
          :disabled="disabled"
          size="large"
        >
          <DropdownItem
            v-for="option in field.options"
            :key="option.value"
            :name="option.name"
            :value="option.value"
          />
        </Dropdown>
        <FormInput
          v-else
          v-model="v$.values[field.name].$model"
          size="large"
          :type="field.secret ? 'password' : 'text'"
          :placeholder="field.placeholder"
          :error="fieldHasErrors(field.name)"
          :disabled="disabled"
          @blur="v$.values[field.name].$touch()"
        />
        <template #error>
          {{ getFirstErrorMessage(field.name) }}
        </template>
      </FormGroup>
    </template>
  </form>
</template>

<script setup>
import { computed, reactive, getCurrentInstance, toRef } from 'vue'
import { useVuelidate } from '@vuelidate/core'
import { requiredIf, helpers } from '@vuelidate/validators'
import { useForm } from '@baserow/modules/core/composables/useForm'

defineOptions({ name: 'DataSyncFieldsForm' })

/**
 * Generic form for the data sync types that only need a few text, secret or
 * dropdown values. `fields` describes every value:
 * `{ name, label, default, secret, required, options, visible, placeholder }`.
 * `required` and `visible` can be a function that receives the form values.
 * A `secret` is never exposed by the backend, so while updating it stays
 * `undefined`, and is omitted from the update request, until the user chooses to
 * change it.
 */
const props = defineProps({
  fields: { type: Array, required: true },
  description: { type: String, required: false, default: '' },
  update: { type: Boolean, required: false, default: false },
  disabled: { type: Boolean, required: false, default: false },
  defaultValues: { type: Object, required: false, default: () => ({}) },
})
const emit = defineEmits(['submitted', 'values-changed'])

const { proxy } = getCurrentInstance()

const initialValues = {}
for (const field of props.fields) {
  if (field.secret && props.update) {
    initialValues[field.name] = undefined
  } else {
    initialValues[field.name] = field.default ?? ''
  }
}
const values = reactive(initialValues)

const evaluate = (flag) => (typeof flag === 'function' ? flag(values) : !!flag)

const isVisible = (field) =>
  field.visible === undefined || evaluate(field.visible)
const isRequired = (field) => evaluate(field.required ?? true)

const visibleFields = computed(() => props.fields.filter(isVisible))

const rules = computed(() => {
  const fieldRules = {}
  for (const field of props.fields) {
    fieldRules[field.name] = {
      required: helpers.withMessage(
        proxy.$t('error.requiredField'),
        requiredIf(
          () =>
            isVisible(field) &&
            isRequired(field) &&
            // An untouched secret is `undefined`, and doesn't have to be provided.
            values[field.name] !== undefined
        )
      ),
    }
  }
  return { values: fieldRules }
})

const v$ = useVuelidate(rules, { values }, { $lazy: true })

const form = useForm({
  defaultValues: toRef(props, 'defaultValues'),
  values,
  allowedValues: props.fields.map((field) => field.name),
  emit,
  v$,
})

const { submit, fieldHasErrors, getFirstErrorMessage } = form

defineExpose(form)
</script>
