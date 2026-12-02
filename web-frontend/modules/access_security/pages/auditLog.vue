<template>
  <div class="layout__col-2-scroll">
    <div class="audit-log">
      <div class="audit-log__header">
        <h1 class="audit-log__title">{{ $t('auditLog.title') }}</h1>
        <Button type="secondary" @click="exportModal.show()">
          {{ $t('auditLog.export') }}
        </Button>
      </div>
      <div class="audit-log__filters">
        <FormInput
          v-model="actionType"
          class="audit-log__filter"
          :placeholder="$t('auditLog.filterActionType')"
          @update:model-value="reload"
        />
        <FormInput
          v-model="fromTimestamp"
          class="audit-log__filter"
          type="date"
          :placeholder="$t('auditLog.filterFrom')"
          @update:model-value="reload"
        />
        <FormInput
          v-model="toTimestamp"
          class="audit-log__filter"
          type="date"
          :placeholder="$t('auditLog.filterTo')"
          @update:model-value="reload"
        />
      </div>

      <div v-if="loading && entries.length === 0" class="loading"></div>
      <div v-else-if="entries.length === 0" class="audit-log__empty">
        {{ $t('auditLog.empty') }}
      </div>
      <table v-else class="audit-log__table">
        <thead>
          <tr>
            <th class="audit-log__cell audit-log__cell--head">
              {{ $t('auditLog.columnUser') }}
            </th>
            <th class="audit-log__cell audit-log__cell--head">
              {{ $t('auditLog.columnType') }}
            </th>
            <th class="audit-log__cell audit-log__cell--head">
              {{ $t('auditLog.columnDescription') }}
            </th>
            <th v-if="admin" class="audit-log__cell audit-log__cell--head">
              {{ $t('auditLog.columnWorkspace') }}
            </th>
            <th class="audit-log__cell audit-log__cell--head">
              {{ $t('auditLog.columnTimestamp') }}
            </th>
            <th class="audit-log__cell audit-log__cell--head">
              {{ $t('auditLog.columnIp') }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="entry in entries" :key="entry.id">
            <td class="audit-log__cell">{{ entry.user }}</td>
            <td class="audit-log__cell">{{ entry.type }}</td>
            <td class="audit-log__cell">{{ entry.description }}</td>
            <td v-if="admin" class="audit-log__cell">{{ entry.workspace }}</td>
            <td class="audit-log__cell">{{ entry.timestamp }}</td>
            <td class="audit-log__cell">{{ entry.ip_address }}</td>
          </tr>
        </tbody>
      </table>

      <div class="audit-log__pagination">
        <Button type="secondary" :disabled="page <= 1" @click="goTo(page - 1)">
          {{ $t('auditLog.previous') }}
        </Button>
        <span>{{ page }}</span>
        <Button type="secondary" :disabled="!hasNext" @click="goTo(page + 1)">
          {{ $t('auditLog.next') }}
        </Button>
      </div>
    </div>
    <AuditLogExportModal
      ref="exportModal"
      :admin="admin"
      :workspace-id="workspaceId"
      :filters="exportFilters"
    />
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useHead, useNuxtApp, useRoute } from '#imports'
import AuditLogService from '@baserow/modules/access_security/services/auditLog'
import AuditLogExportModal from '@baserow/modules/access_security/components/audit_log/AuditLogExportModal'
import { notifyIf } from '@baserow/modules/core/utils/error'

definePageMeta({
  layout: 'app',
  middleware: 'authenticated',
})

const { $client, $i18n } = useNuxtApp()
const route = useRoute()
useHead({ title: $i18n.t('auditLog.title') })

const service = AuditLogService($client)
const admin = computed(() => route.name === 'admin-audit-log')
const workspaceId = computed(() =>
  route.params.workspaceId ? parseInt(route.params.workspaceId) : null
)

const entries = ref([])
const loading = ref(false)
const page = ref(1)
const hasNext = ref(false)
const actionType = ref('')
const fromTimestamp = ref('')
const toTimestamp = ref('')
const exportModal = ref(null)

function toIso(value, endOfDay) {
  return value ? `${value}T${endOfDay ? '23:59:59' : '00:00:00'}Z` : undefined
}

const filters = computed(() => {
  const result = {}
  if (actionType.value) result.action_type = actionType.value
  if (fromTimestamp.value) result.from_timestamp = toIso(fromTimestamp.value)
  if (toTimestamp.value) result.to_timestamp = toIso(toTimestamp.value, true)
  return result
})
const exportFilters = computed(() => {
  const result = {}
  if (actionType.value) result.filter_action_type = actionType.value
  if (fromTimestamp.value)
    result.filter_from_timestamp = toIso(fromTimestamp.value)
  if (toTimestamp.value)
    result.filter_to_timestamp = toIso(toTimestamp.value, true)
  return result
})

async function load() {
  loading.value = true
  try {
    const { data } = await service.list({
      admin: admin.value,
      workspaceId: workspaceId.value,
      page: page.value,
      filters: filters.value,
    })
    entries.value = data.results
    hasNext.value = !!data.next
  } catch (e) {
    notifyIf(e)
  } finally {
    loading.value = false
  }
}

function reload() {
  page.value = 1
  return load()
}

function goTo(newPage) {
  page.value = newPage
  return load()
}

onMounted(load)
</script>
