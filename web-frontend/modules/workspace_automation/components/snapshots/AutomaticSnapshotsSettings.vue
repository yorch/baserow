<template>
  <div v-if="canRead" class="automatic-snapshots-settings">
    <h3 class="automatic-snapshots-settings__title">
      {{ $t('automaticSnapshotsSettings.title') }}
    </h3>
    <p class="automatic-snapshots-settings__intro">
      {{ $t('automaticSnapshotsSettings.intro') }}
    </p>
    <div v-if="loading" class="loading"></div>
    <template v-else-if="data">
      <section class="automatic-snapshots-settings__card">
        <div class="automatic-snapshots-settings__card-body">
          <div class="automatic-snapshots-settings__card-title">
            {{ $t('automaticSnapshotsSettings.workspaceDefault') }}
          </div>
          <div class="automatic-snapshots-settings__muted">
            {{
              data.workspace_default
                ? describeSchedule(t, data.workspace_default)
                : $t('automaticSnapshots.off')
            }}
          </div>
        </div>
        <div v-if="canUpdate" class="automatic-snapshots-settings__actions">
          <Button
            v-if="data.workspace_default"
            type="secondary"
            size="small"
            :disabled="saving"
            @click="removeDefault"
          >
            {{ $t('automaticSnapshotsSettings.removeDefault') }}
          </Button>
          <Button size="small" @click="openModal('default')">
            {{ $t('automaticSnapshots.edit') }}
          </Button>
        </div>
      </section>

      <section
        v-if="applications.length > 0"
        class="automatic-snapshots-settings__applications"
      >
        <div class="automatic-snapshots-settings__bulk">
          <h4 class="automatic-snapshots-settings__card-title">
            {{ $t('automaticSnapshotsSettings.applications') }}
          </h4>
          <div v-if="canUpdate" class="automatic-snapshots-settings__actions">
            <Button
              type="secondary"
              size="small"
              :disabled="selected.length === 0 || saving"
              @click="resetSelected"
            >
              {{ $t('automaticSnapshotsSettings.resetSelected') }}
            </Button>
            <Button
              size="small"
              :disabled="selected.length === 0 || saving"
              @click="openModal('bulk')"
            >
              {{ $t('automaticSnapshotsSettings.applySelected') }}
            </Button>
          </div>
        </div>
        <table class="automatic-snapshots-settings__table">
          <thead>
            <tr>
              <th v-if="canUpdate"></th>
              <th>{{ $t('automaticSnapshotsSettings.columnApplication') }}</th>
              <th>{{ $t('automaticSnapshotsSettings.columnSchedule') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="application in applications" :key="application.id">
              <td v-if="canUpdate">
                <Checkbox
                  :checked="selected.includes(application.id)"
                  @input="toggle(application.id)"
                />
              </td>
              <td>{{ application.name }}</td>
              <td>{{ scheduleText(application.id) }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <AutomaticSnapshotScheduleModal
        ref="scheduleModal"
        :title="modalTitle"
        :schedule="modalSchedule"
        :min-interval-minutes="data.min_interval_minutes"
        :loading="saving"
        @submit="submitModal"
      />
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useNuxtApp } from '#app'
import AutomaticSnapshotScheduleModal from '@baserow/modules/workspace_automation/components/snapshots/AutomaticSnapshotScheduleModal'
import AutomaticSnapshotsService from '@baserow/modules/workspace_automation/services/automaticSnapshots'
import {
  OPERATIONS,
  describeSchedule,
} from '@baserow/modules/workspace_automation/utils/automaticSnapshots'
import { notifyIf } from '@baserow/modules/core/utils/error'

const props = defineProps({
  workspace: { type: Object, required: true },
  // Provided by the core snapshot settings, not needed here.
  snapshotSettings: { type: Object, required: false, default: null },
})

const { $client, $hasPermission, $store } = useNuxtApp()
const { t } = useI18n()
const service = AutomaticSnapshotsService($client)

const loading = ref(true)
const saving = ref(false)
const data = ref(null)
const selected = ref([])
const modalMode = ref('default')
const scheduleModal = ref(null)

const canRead = computed(() =>
  $hasPermission(OPERATIONS.readWorkspace, props.workspace, props.workspace.id)
)
const canUpdate = computed(() =>
  $hasPermission(
    OPERATIONS.updateWorkspace,
    props.workspace,
    props.workspace.id
  )
)

const applications = computed(() =>
  $store.getters['application/getAllOfWorkspace'](props.workspace)
)

const modalTitle = computed(() =>
  modalMode.value === 'default'
    ? t('automaticSnapshotsSettings.defaultModalTitle')
    : t('automaticSnapshotsSettings.bulkModalTitle', {
        count: selected.value.length,
      })
)
const modalSchedule = computed(() =>
  modalMode.value === 'default' ? data.value.workspace_default : null
)

const scheduleById = computed(() => {
  const map = {}
  for (const schedule of data.value?.application_schedules || []) {
    map[schedule.application_id] = schedule
  }
  return map
})

function scheduleText(applicationId) {
  const own = scheduleById.value[applicationId]
  if (own) {
    return own.enabled ? describeSchedule(t, own) : t('automaticSnapshots.off')
  }
  return data.value.workspace_default
    ? t('automaticSnapshots.followsDefault', {
        schedule: describeSchedule(t, data.value.workspace_default),
      })
    : t('automaticSnapshots.off')
}

function toggle(id) {
  selected.value = selected.value.includes(id)
    ? selected.value.filter((value) => value !== id)
    : [...selected.value, id]
}

function openModal(mode) {
  modalMode.value = mode
  scheduleModal.value.show()
}

async function load() {
  try {
    const { data: response } = await service.getWorkspace(props.workspace.id)
    data.value = response
  } catch (e) {
    notifyIf(e, 'application')
  } finally {
    loading.value = false
  }
}

async function run(callback) {
  saving.value = true
  try {
    await callback()
    scheduleModal.value?.hide()
    await load()
  } catch (e) {
    notifyIf(e, 'application')
  } finally {
    saving.value = false
  }
}

function submitModal(values) {
  const body = { ...values, enabled: true }
  if (modalMode.value === 'bulk') {
    return run(async () => {
      await service.bulk(props.workspace.id, {
        application_ids: selected.value,
        action: 'apply',
        schedule: body,
      })
      selected.value = []
    })
  }
  return run(() =>
    data.value.workspace_default
      ? service.updateWorkspace(props.workspace.id, body)
      : service.createWorkspace(props.workspace.id, body)
  )
}

function removeDefault() {
  return run(() => service.deleteWorkspace(props.workspace.id))
}

function resetSelected() {
  return run(async () => {
    await service.bulk(props.workspace.id, {
      application_ids: selected.value,
      action: 'reset',
    })
    selected.value = []
  })
}

onMounted(() => {
  if (canRead.value) {
    load()
  }
})
</script>
