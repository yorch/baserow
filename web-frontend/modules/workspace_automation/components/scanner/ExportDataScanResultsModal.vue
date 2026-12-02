<template>
  <Modal ref="modal" @hidden="stopPolling">
    <h2 class="box__title">{{ $t('dataScanner.exportTitle') }}</h2>
    <Error :error="error" />
    <FormGroup :label="$t('dataScanner.exportSeparator')" class="margin-top-2">
      <Dropdown v-model="values.csv_column_separator" :disabled="isRunning">
        <DropdownItem
          v-for="separator in separators"
          :key="separator.value"
          :name="separator.name"
          :value="separator.value"
        />
      </Dropdown>
    </FormGroup>
    <FormGroup :label="$t('dataScanner.exportCharset')" class="margin-top-2">
      <Dropdown v-model="values.export_charset" :disabled="isRunning">
        <DropdownItem
          v-for="charset in charsets"
          :key="charset"
          :name="charset"
          :value="charset"
        />
      </Dropdown>
    </FormGroup>
    <FormGroup class="margin-top-2">
      <Checkbox v-model="values.csv_first_row_header" :disabled="isRunning">
        {{ $t('dataScanner.exportHeader') }}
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
        {{ $t('dataScanner.exportDownload') }}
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
        {{ $t('dataScanner.exportStart') }}
      </Button>
    </div>
  </Modal>
</template>

<script setup>
import { computed, onBeforeUnmount, reactive, ref } from 'vue'
import { useNuxtApp } from '#app'
import DataScannerService from '@baserow/modules/workspace_automation/services/dataScanner'
import JobService from '@baserow/modules/core/services/job'
import { notifyIf } from '@baserow/modules/core/utils/error'

const POLL_INTERVAL = 1000

const props = defineProps({
  scanId: { type: Number, required: false, default: null },
})

const { $client } = useNuxtApp()
const { t } = useI18n()
const service = DataScannerService($client)
const jobService = JobService($client)

const modal = ref(null)
const job = ref(null)
const error = ref(null)
let timer = null

const values = reactive({
  csv_column_separator: ',',
  export_charset: 'utf-8',
  csv_first_row_header: true,
})
const separators = [
  { name: ',', value: ',' },
  { name: ';', value: ';' },
  { name: '|', value: '|' },
  { name: 'tab', value: 'tab' },
]
const charsets = ['utf-8', 'iso-8859-1', 'utf-16']

const isRunning = computed(
  () => job.value !== null && ['pending', 'started'].includes(job.value.state)
)
const filename = computed(
  () => `data_scan_results_${new Date().toISOString().slice(0, 10)}.csv`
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
      error.value = { title: t('dataScanner.exportFailed') }
    } else if (data.state === 'cancelled') {
      error.value = { title: t('dataScanner.exportCancelled') }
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
    const { data } = await service.exportResults({
      ...values,
      filter_scan_id: props.scanId,
    })
    job.value = data
    timer = setTimeout(poll, POLL_INTERVAL)
  } catch (e) {
    notifyIf(e)
  }
}

onBeforeUnmount(stopPolling)

defineExpose({
  show() {
    job.value = null
    error.value = null
    modal.value.show()
  },
})
</script>
