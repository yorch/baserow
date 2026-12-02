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
      <span v-if="scanId" class="data-scanner__filter">
        {{ $t('dataScanner.filterByScan') }}: {{ scanName || scanId }}
        <a @click="clearFilters">{{ $t('dataScanner.clearFilters') }}</a>
      </span>
      <Button type="secondary" @click="$refs.exportModal.show()">
        {{ $t('dataScanner.exportToCsv') }}
      </Button>
    </div>

    <div v-if="loading && results.length === 0" class="loading"></div>
    <div v-else-if="results.length === 0" class="data-scanner__empty">
      <h2>{{ $t('dataScanner.noResults') }}</h2>
      <p>{{ $t('dataScanner.noResultsDescription') }}</p>
    </div>
    <table v-else class="data-scanner__table">
      <thead>
        <tr>
          <th>{{ $t('dataScanner.columnScan') }}</th>
          <th>{{ $t('dataScanner.columnWorkspace') }}</th>
          <th>{{ $t('dataScanner.columnDatabase') }}</th>
          <th>{{ $t('dataScanner.columnTable') }}</th>
          <th>{{ $t('dataScanner.columnField') }}</th>
          <th>{{ $t('dataScanner.columnRowId') }}</th>
          <th>{{ $t('dataScanner.columnMatchedValue') }}</th>
          <th>{{ $t('dataScanner.columnFirstIdentified') }}</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="result in results" :key="result.id">
          <td>{{ result.scan_name }}</td>
          <td>{{ result.workspace_name }}</td>
          <td>{{ result.database_name }}</td>
          <td>{{ result.table_name }}</td>
          <td>{{ result.field_name }}</td>
          <td>
            <nuxt-link :to="getResultRoute(result)">{{
              result.row_id
            }}</nuxt-link>
          </td>
          <td>{{ result.matched_value }}</td>
          <td>{{ formatDate(result.first_identified_on) }}</td>
          <td>
            <Button type="secondary" size="tiny" @click="resolve(result)">
              {{ $t('dataScanner.resolveResult') }}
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
    <ExportDataScanResultsModal ref="exportModal" :scan-id="scanId" />
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useNuxtApp } from '#app'
import moment from '@baserow/modules/core/moment'
import DataScannerService from '@baserow/modules/workspace_automation/services/dataScanner'
import DataScannerTabs from '@baserow/modules/workspace_automation/components/scanner/DataScannerTabs'
import ExportDataScanResultsModal from '@baserow/modules/workspace_automation/components/scanner/ExportDataScanResultsModal'
import { getResultRoute } from '@baserow/modules/workspace_automation/utils/dataScanner'
import { notifyIf } from '@baserow/modules/core/utils/error'

const PAGE_SIZE = 100

const { $client, $store } = useNuxtApp()
const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const service = DataScannerService($client)

const results = ref([])
const count = ref(0)
const page = ref(1)
const search = ref('')
const loading = ref(true)
let searchTimer = null

const scanId = computed(() =>
  route.query.scan_id ? parseInt(route.query.scan_id, 10) : null
)
const scanName = computed(() => route.query.scan_name || '')
const totalPages = computed(() => Math.ceil(count.value / PAGE_SIZE))

const formatDate = (value) => moment(value).format('L LT')

async function load() {
  try {
    const { data } = await service.listResults({
      page: page.value,
      search: search.value,
      scanId: scanId.value,
    })
    results.value = data.results
    count.value = data.count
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

function clearFilters() {
  router.replace({ name: 'admin-data-scanner-results' })
  page.value = 1
  // The route query is updated asynchronously.
  setTimeout(load, 0)
}

async function resolve(result) {
  try {
    await service.deleteResult(result.id)
    $store.dispatch('toast/info', { title: t('dataScanner.resultResolved') })
    await load()
  } catch (e) {
    notifyIf(e)
  }
}

onMounted(load)
onBeforeUnmount(() => clearTimeout(searchTimer))
</script>
