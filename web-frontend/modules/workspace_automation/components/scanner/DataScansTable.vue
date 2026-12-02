<template>
  <div class="data-scanner">
    <DataScannerTabs />
    <div class="data-scanner__toolbar">
      <FormInput
        v-model="search"
        class="data-scanner__search"
        icon="iconoir-search"
        :placeholder="$t('dataScanner.search')"
        @update:model-value="onSearch"
      />
      <Button icon="iconoir-plus" @click="$refs.scanModal.show()">
        {{ $t('dataScanner.createScan') }}
      </Button>
    </div>

    <div v-if="loading && scans.length === 0" class="loading"></div>
    <div v-else-if="scans.length === 0" class="data-scanner__empty">
      <h2>{{ $t('dataScanner.noScans') }}</h2>
      <p>{{ $t('dataScanner.noScansDescription') }}</p>
    </div>
    <table v-else class="data-scanner__table">
      <thead>
        <tr>
          <th>{{ $t('dataScanner.columnName') }}</th>
          <th>{{ $t('dataScanner.columnType') }}</th>
          <th>{{ $t('dataScanner.columnFrequency') }}</th>
          <th>{{ $t('dataScanner.columnStatus') }}</th>
          <th>{{ $t('dataScanner.columnLastRun') }}</th>
          <th>{{ $t('dataScanner.columnResults') }}</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="scan in scans" :key="scan.id">
          <td>{{ scan.name }}</td>
          <td>{{ $t(SCAN_TYPE_LABELS[scan.scan_type]) }}</td>
          <td>{{ $t(FREQUENCY_LABELS[scan.frequency]) }}</td>
          <td>{{ statusText(scan) }}</td>
          <td>
            {{
              scan.last_run_finished_at
                ? formatDate(scan.last_run_finished_at)
                : ''
            }}
          </td>
          <td>
            <nuxt-link
              :to="{
                name: 'admin-data-scanner-results',
                query: { scan_id: scan.id, scan_name: scan.name },
              }"
            >
              {{
                $t(
                  'dataScanner.viewResults',
                  { count: scan.results_count },
                  scan.results_count
                )
              }}
            </nuxt-link>
          </td>
          <td class="data-scanner__actions">
            <Button
              type="secondary"
              size="tiny"
              :disabled="scan.is_running"
              @click="run(scan)"
            >
              {{ $t('dataScanner.runNow') }}
            </Button>
            <Button
              type="secondary"
              size="tiny"
              @click="$refs.scanModal.show(scan)"
            >
              {{ $t('dataScanner.edit') }}
            </Button>
            <Button
              type="danger"
              size="tiny"
              @click="$refs.deleteModal.show(scan)"
            >
              {{ $t('dataScanner.delete') }}
            </Button>
          </td>
        </tr>
      </tbody>
    </table>
    <Paginator
      v-if="totalPages > 1"
      :total-pages="totalPages"
      :page="page"
      @change-page="changePage"
    />
    <DataScanModal ref="scanModal" @saved="load" />
    <DeleteDataScanModal ref="deleteModal" @deleted="load" />
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useNuxtApp } from '#app'
import moment from '@baserow/modules/core/moment'
import DataScannerService from '@baserow/modules/workspace_automation/services/dataScanner'
import DataScannerTabs from '@baserow/modules/workspace_automation/components/scanner/DataScannerTabs'
import DataScanModal from '@baserow/modules/workspace_automation/components/scanner/DataScanModal'
import DeleteDataScanModal from '@baserow/modules/workspace_automation/components/scanner/DeleteDataScanModal'
import {
  FREQUENCY_LABELS,
  SCAN_TYPE_LABELS,
  getScanStatus,
} from '@baserow/modules/workspace_automation/utils/dataScanner'
import { notifyIf } from '@baserow/modules/core/utils/error'

const PAGE_SIZE = 100
const POLL_INTERVAL = 5000

const { $client } = useNuxtApp()
const { t } = useI18n()
const service = DataScannerService($client)

const scans = ref([])
const count = ref(0)
const page = ref(1)
const search = ref('')
const loading = ref(true)
let pollTimer = null
let searchTimer = null

const totalPages = computed(() => Math.ceil(count.value / PAGE_SIZE))

const formatDate = (value) => moment(value).format('L LT')

function statusText(scan) {
  const status = getScanStatus(scan)
  if (status === 'running') {
    return t('dataScanner.runningSince', {
      time: formatDate(scan.last_run_started_at),
    })
  }
  return status === 'idle' ? t('dataScanner.idle') : t('dataScanner.neverRun')
}

async function load() {
  clearTimeout(pollTimer)
  try {
    const { data } = await service.listScans({
      page: page.value,
      search: search.value,
    })
    scans.value = data.results
    count.value = data.count
    // Refresh the table until no scan is running anymore.
    if (data.results.some((scan) => scan.is_running)) {
      pollTimer = setTimeout(load, POLL_INTERVAL)
    }
  } catch (e) {
    notifyIf(e)
  } finally {
    loading.value = false
  }
}

function onSearch() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    page.value = 1
    load()
  }, 300)
}

function changePage(newPage) {
  page.value = newPage
  load()
}

async function run(scan) {
  try {
    await service.triggerScan(scan.id)
    await load()
  } catch (e) {
    notifyIf(e)
  }
}

onMounted(load)
onBeforeUnmount(() => {
  clearTimeout(pollTimer)
  clearTimeout(searchTimer)
})
</script>
