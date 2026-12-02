<template>
  <div>
    <div class="row">
      <div class="col col-12">
        <FormGroup
          small-label
          :label="$t('tableExcelExporter.includeHeader')"
          required
          class="margin-bottom-2"
        >
          <Checkbox v-model="values.excel_include_header" :disabled="loading">{{
            $t('common.yes')
          }}</Checkbox>
        </FormGroup>
      </div>
    </div>
    <div class="row">
      <div class="col col-6">
        <FormGroup
          small-label
          :label="$t('exportTableForm.includeRowId')"
          required
        >
          <Checkbox v-model="values.include_row_id" :disabled="loading">{{
            $t('common.yes')
          }}</Checkbox>
        </FormGroup>
      </div>
      <div class="col col-6">
        <FormGroup
          small-label
          :label="$t('exportTableForm.includePrimaryField')"
          required
        >
          <Checkbox
            v-model="values.include_primary_field"
            :disabled="loading"
            >{{ $t('common.yes') }}</Checkbox
          >
        </FormGroup>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, toRef } from 'vue'
import { useForm } from '@baserow/modules/core/composables/useForm'

defineOptions({ name: 'TableExcelExporter' })

const props = defineProps({
  loading: { type: Boolean, required: true },
  defaultValues: { type: Object, required: false, default: () => ({}) },
})
const emit = defineEmits(['submitted', 'values-changed'])

const values = reactive({
  excel_include_header: true,
  include_row_id: true,
  include_primary_field: true,
})

useForm({
  defaultValues: toRef(props, 'defaultValues'),
  values,
  emit,
})
</script>
