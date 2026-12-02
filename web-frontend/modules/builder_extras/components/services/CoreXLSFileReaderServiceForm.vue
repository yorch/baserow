<template>
  <form @submit.prevent>
    <FormGroup
      v-for="input in formulaInputs"
      :key="input.name"
      class="margin-bottom-2"
      :label="$t(`coreXLSFileReaderServiceForm.${input.label}`)"
      :required="input.required"
      small-label
    >
      <InjectedFormulaInput
        v-model="values[input.name]"
        :allow-node-selection="input.nodeSelection"
        :disabled="disabled"
        :placeholder="$t(`coreXLSFileReaderServiceForm.${input.placeholder}`)"
      />
    </FormGroup>
    <FormGroup class="margin-bottom-2">
      <Checkbox v-model="values.first_line_is_header" :disabled="disabled">
        {{ $t('coreXLSFileReaderServiceForm.firstLineIsHeader') }}
      </Checkbox>
    </FormGroup>
  </form>
</template>

<script setup>
import { computed, reactive, toRef } from 'vue'
import { useForm } from '@baserow/modules/core/composables/useForm'
import InjectedFormulaInput from '@baserow/modules/core/components/formula/InjectedFormulaInput'
import Checkbox from '@baserow/modules/core/components/Checkbox'

defineOptions({ name: 'CoreXLSFileReaderServiceForm' })

const props = defineProps({
  defaultValues: { type: Object, required: false, default: () => ({}) },
  disabled: { type: Boolean, required: false, default: false },
  hiddenFormFields: { type: Array, required: false, default: () => [] },
})
const emit = defineEmits(['submitted', 'values-changed'])

const FORMULA_INPUTS = [
  {
    name: 'file',
    label: 'file',
    placeholder: 'filePlaceholder',
    required: true,
    nodeSelection: 'object',
  },
  {
    name: 'sheet_name',
    label: 'sheetName',
    placeholder: 'sheetNamePlaceholder',
    required: false,
    nodeSelection: undefined,
  },
]

const values = reactive({
  file: {},
  sheet_name: {},
  first_line_is_header: true,
})

const formulaInputs = computed(() =>
  FORMULA_INPUTS.filter(({ name }) => !props.hiddenFormFields.includes(name))
)

const form = useForm({
  defaultValues: toRef(props, 'defaultValues'),
  values,
  allowedValues: FORMULA_INPUTS.map(({ name }) => name).concat(
    'first_line_is_header'
  ),
  emit,
})

for (const name of props.hiddenFormFields) {
  delete values[name]
}

defineExpose(form)
</script>
