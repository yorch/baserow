<template>
  <Modal ref="modal" @hidden="stopPolling">
    <h2 class="box__title">{{ $t('auditLog.exportTitle') }}</h2>
    <Error :error="error" />
    <FormGroup :label="$t('auditLog.exportSeparator')" class="margin-top-2">
      <Dropdown v-model="values.csv_column_separator" :disabled="isRunning">
        <DropdownItem
          v-for="separator in separators"
          :key="separator.value"
          :name="separator.name"
          :value="separator.value"
        />
      </Dropdown>
    </FormGroup>
    <FormGroup class="margin-top-2">
      <Checkbox v-model="values.csv_first_row_header" :disabled="isRunning">
        {{ $t('auditLog.exportHeader') }}
      </Checkbox>
    </FormGroup>
    <div class="actions">
      <ProgressBar
        v-if="job"
        :value="job.progress_percentage"
        :status="job.state"
      />
      <DownloadLink
        v-if="job && job.state === 'finished'"
        class="button button--large button--full-width"
        :url="job.url"
        :filename="filename"
        :loading-class="'button--loading'"
      >
        {{ $t('auditLog.exportDownload') }}
      </DownloadLink>
      <Button
        v-else
        type="primary"
        size="large"
        full-width
        :loading="isRunning"
        :disabled="isRunning"
        @click="start"
      >
        {{ $t('auditLog.exportStart') }}
      </Button>
    </div>
  </Modal>
</template>

<script setup>
import { computed, onBeforeUnmount, reactive, ref } from 'vue'
import { useNuxtApp } from '#app'
import AuditLogService from '@baserow/modules/access_security/services/auditLog'
import JobService from '@baserow/modules/core/services/job'
import { notifyIf } from '@baserow/modules/core/utils/error'

const POLL_INTERVAL = 1000

const props = defineProps({
  admin: { type: Boolean, required: false, default: false },
  workspaceId: { type: Number, required: false, default: null },
  // The filters of the table, in the shape of the `filter_*` job parameters.
  filters: { type: Object, required: false, default: () => ({}) },
})

const { $client } = useNuxtApp()
const { t } = useI18n()
const service = AuditLogService($client)
const jobService = JobService($client)

const modal = ref(null)
const job = ref(null)
const error = ref(null)
let timer = null

const values = reactive({
  csv_column_separator: ',',
  csv_first_row_header: true,
})
const separators = [
  { name: ',', value: ',' },
  { name: ';', value: ';' },
  { name: '|', value: '|' },
  { name: 'tab', value: 'tab' },
]

const isRunning = computed(
  () => job.value !== null && ['pending', 'started'].includes(job.value.state)
)
const filename = computed(
  () => `audit_log_${new Date().toISOString().slice(0, 10)}.csv`
)

function stopPolling() {
  clearTimeout(timer)
  timer = null
}

async function poll() {
  try {
    const { data } = await jobService.get(job.value.id)
    job.value = data
    if (data.state === 'failed') {
      error.value = { title: t('auditLog.exportFailed') }
    } else if (data.state === 'cancelled') {
      error.value = { title: t('auditLog.exportCancelled') }
    } else if (data.state !== 'finished') {
      timer = setTimeout(poll, POLL_INTERVAL)
    }
  } catch (e) {
    notifyIf(e)
  }
}

async function start() {
  error.value = null
  try {
    const { data } = await service.export({
      admin: props.admin,
      workspaceId: props.workspaceId,
      values: { ...values, ...props.filters },
    })
    job.value = data
    timer = setTimeout(poll, POLL_INTERVAL)
  } catch (e) {
    notifyIf(e)
  }
}

onBeforeUnmount(stopPolling)

defineExpose({
  show: () => {
    job.value = null
    error.value = null
    modal.value.show()
  },
  hide: () => modal.value.hide(),
})
</script>
