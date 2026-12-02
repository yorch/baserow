<template>
  <DataSyncFieldsForm
    ref="form"
    :fields="fields"
    :description="$t('githubIssuesDataSync.description')"
    :update="update"
    :disabled="disabled"
    :default-values="defaultValues"
    @submitted="$emit('submitted', $event)"
    @values-changed="$emit('values-changed', $event)"
  />
</template>

<script setup>
import { computed, getCurrentInstance, ref } from 'vue'
import DataSyncFieldsForm from '@baserow/modules/data_sync_types/components/dataSync/DataSyncFieldsForm'

defineOptions({ name: 'GitHubIssuesDataSync' })

defineProps({
  update: { type: Boolean, required: false, default: false },
  disabled: { type: Boolean, required: false, default: false },
  defaultValues: { type: Object, required: false, default: () => ({}) },
})
defineEmits(['submitted', 'values-changed'])

const { proxy } = getCurrentInstance()
const form = ref(null)

const fields = computed(() => [
  {
    name: 'github_issues_owner',
    label: proxy.$t('githubIssuesDataSync.owner'),
  },
  {
    name: 'github_issues_repo',
    label: proxy.$t('githubIssuesDataSync.repo'),
  },
  {
    name: 'github_issues_api_token',
    label: proxy.$t('githubIssuesDataSync.token'),
    secret: true,
  },
])

defineExpose({
  submit: (...args) => form.value.submit(...args),
  isFormValid: (...args) => form.value.isFormValid(...args),
  getFormValues: (...args) => form.value.getFormValues(...args),
  touch: (...args) => form.value.touch(...args),
  reset: (...args) => form.value.reset(...args),
})
</script>
