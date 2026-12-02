<template>
  <DataSyncFieldsForm
    ref="form"
    :fields="fields"
    :description="$t('jiraIssuesDataSync.description')"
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

defineOptions({ name: 'JiraIssuesDataSync' })

defineProps({
  update: { type: Boolean, required: false, default: false },
  disabled: { type: Boolean, required: false, default: false },
  defaultValues: { type: Object, required: false, default: () => ({}) },
})
defineEmits(['submitted', 'values-changed'])

const { proxy } = getCurrentInstance()
const form = ref(null)

const fields = computed(() => [
  { name: 'jira_url', label: proxy.$t('jiraIssuesDataSync.url') },
  {
    name: 'jira_project_key',
    label: proxy.$t('jiraIssuesDataSync.projectKey'),
    required: false,
  },
  {
    name: 'jira_authentication',
    label: proxy.$t('jiraIssuesDataSync.authentication'),
    default: 'API_TOKEN',
    options: [
      {
        name: proxy.$t('jiraIssuesDataSync.apiToken'),
        value: 'API_TOKEN',
      },
      {
        name: proxy.$t('jiraIssuesDataSync.personalAccessToken'),
        value: 'PERSONAL_ACCESS_TOKEN',
      },
    ],
  },
  {
    name: 'jira_username',
    label: proxy.$t('jiraIssuesDataSync.username'),
    visible: (values) => values.jira_authentication === 'API_TOKEN',
  },
  {
    name: 'jira_api_token',
    label: proxy.$t('jiraIssuesDataSync.token'),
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
