<template>
  <div>
    <div class="row">
      <div class="col col-12">
        <FormGroup
          small-label
          :label="$t('tableFileExporter.organizeFiles')"
          required
        >
          <Checkbox v-model="values.organize_files" :disabled="loading">{{
            $t('common.yes')
          }}</Checkbox>
        </FormGroup>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, toRef } from 'vue'
import { useForm } from '@baserow/modules/core/composables/useForm'

defineOptions({ name: 'TableFileExporter' })

const props = defineProps({
  loading: { type: Boolean, required: true },
  defaultValues: { type: Object, required: false, default: () => ({}) },
})
const emit = defineEmits(['submitted', 'values-changed'])

// The backend default is to organize the files, but in the UI the user opts in.
const values = reactive({
  organize_files: false,
})

useForm({
  defaultValues: toRef(props, 'defaultValues'),
  values,
  emit,
})
</script>
