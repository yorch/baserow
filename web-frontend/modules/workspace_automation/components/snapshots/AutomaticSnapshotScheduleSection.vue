<template>
  <div v-if="canRead" class="automatic-snapshot-section">
    <div v-if="loading" class="loading"></div>
    <template v-else-if="overview">
      <div class="automatic-snapshot-section__head">
        <div>
          <div class="automatic-snapshot-section__title">
            {{ $t('automaticSnapshots.title') }}
          </div>
          <div class="automatic-snapshot-section__state">
            {{ stateText }}
          </div>
          <div
            v-if="overview.last_run && overview.last_run.error"
            class="automatic-snapshot-section__error"
          >
            {{
              $t('automaticSnapshots.lastRunFailed', {
                error: overview.last_run.error,
              })
            }}
          </div>
        </div>
        <div v-if="canUpdate" class="automatic-snapshot-section__actions">
          <Button
            v-if="overview.state !== 'workspace_default'"
            type="secondary"
            size="small"
            :disabled="saving"
            @click="followDefault"
          >
            {{ $t('automaticSnapshots.followDefault') }}
          </Button>
          <Button
            v-if="overview.state !== 'off'"
            type="secondary"
            size="small"
            :disabled="saving"
            @click="turnOff"
          >
            {{ $t('automaticSnapshots.turnOff') }}
          </Button>
          <Button
            type="secondary"
            size="small"
            @click="$refs.scheduleModal.show()"
          >
            {{ $t('automaticSnapshots.edit') }}
          </Button>
        </div>
      </div>
      <AutomaticSnapshotScheduleModal
        ref="scheduleModal"
        :title="$t('automaticSnapshots.modalTitle')"
        :schedule="overview.schedule || overview.workspace_default"
        :min-interval-minutes="overview.min_interval_minutes"
        :loading="saving"
        @submit="save"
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
  buildPayload,
  describeSchedule,
  getDefaultValues,
} from '@baserow/modules/workspace_automation/utils/automaticSnapshots'
import { notifyIf } from '@baserow/modules/core/utils/error'

const props = defineProps({
  application: { type: Object, required: true },
})

const { $client, $hasPermission } = useNuxtApp()
const { t } = useI18n()
const service = AutomaticSnapshotsService($client)

const loading = ref(true)
const saving = ref(false)
const overview = ref(null)
const scheduleModal = ref(null)

const workspaceId = computed(() => props.application.workspace?.id)
const canRead = computed(() =>
  $hasPermission(
    OPERATIONS.readApplication,
    props.application,
    workspaceId.value
  )
)
const canUpdate = computed(() =>
  $hasPermission(
    OPERATIONS.updateApplication,
    props.application,
    workspaceId.value
  )
)

const stateText = computed(() => {
  const {
    state,
    schedule,
    workspace_default: workspaceDefault,
  } = overview.value
  if (state === 'own_schedule') {
    return describeSchedule(t, schedule)
  }
  if (state === 'workspace_default') {
    return t('automaticSnapshots.followsDefault', {
      schedule: describeSchedule(t, workspaceDefault),
    })
  }
  return t('automaticSnapshots.off')
})

async function load() {
  loading.value = true
  try {
    const { data } = await service.getApplication(props.application.id)
    overview.value = data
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

function save(values) {
  const body = { ...values, enabled: true }
  return run(() =>
    overview.value.schedule !== null
      ? service.updateApplication(props.application.id, body)
      : service.createApplication(props.application.id, body)
  )
}

function followDefault() {
  return run(() => service.deleteApplication(props.application.id))
}

function turnOff() {
  return run(async () => {
    if (overview.value.schedule !== null) {
      await service.updateApplication(props.application.id, { enabled: false })
    } else {
      const values = getDefaultValues(overview.value.min_interval_minutes)
      await service.createApplication(props.application.id, {
        ...buildPayload(values),
        enabled: false,
      })
    }
  })
}

onMounted(() => {
  if (canRead.value) {
    load()
  }
})
</script>
