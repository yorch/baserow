<template>
  <div class="configure-data-sync-periodic-interval">
    <h2 class="box__title">
      {{ $t('configureDataSyncPeriodicInterval.title') }}
    </h2>
    <div v-if="loading" class="loading"></div>
    <template v-else-if="loaded">
      <Alert
        v-if="interval.automatically_deactivated"
        type="warning"
        class="margin-bottom-2"
      >
        <template #title>{{
          $t('configureDataSyncPeriodicInterval.deactivatedTitle')
        }}</template>
        {{ $t('configureDataSyncPeriodicInterval.deactivated') }}
      </Alert>
      <DataSyncPeriodicIntervalForm
        ref="form"
        :default-values="interval"
        :disabled="saving"
      />
      <Error :error="error"></Error>
      <div class="align-right">
        <Button
          type="primary"
          size="large"
          :loading="saving"
          :disabled="saving"
          @click="save"
        >
          {{ $t('action.save') }}
        </Button>
      </div>
    </template>
    <Error v-else :error="error"></Error>
  </div>
</template>

<script setup>
import { getCurrentInstance, onMounted, ref } from 'vue'
import DataSyncService from '@baserow/modules/data_sync_types/services/dataSync'
import DataSyncPeriodicIntervalForm from '@baserow/modules/data_sync_types/components/dataSync/DataSyncPeriodicIntervalForm'

defineOptions({ name: 'ConfigureDataSyncPeriodicInterval' })

const props = defineProps({
  database: { type: Object, required: true },
  table: { type: Object, required: true },
})
defineEmits(['hide'])

const { proxy } = getCurrentInstance()

const loading = ref(false)
const loaded = ref(false)
const saving = ref(false)
const interval = ref({})
const form = ref(null)
const error = ref({ visible: false, title: '', message: '' })

const setError = (e) => {
  if (!e.handler) {
    throw e
  }
  const message = e.handler.getMessage()
  error.value = {
    visible: true,
    title: message.title,
    message: message.message,
  }
  e.handler.handled()
}

onMounted(async () => {
  loading.value = true
  try {
    const { data } = await DataSyncService(proxy.$client).getPeriodicInterval(
      props.table.data_sync.id
    )
    interval.value = data
    loaded.value = true
  } catch (e) {
    setError(e)
  } finally {
    loading.value = false
  }
})

const save = async () => {
  const payload = form.value.getValues()
  saving.value = true
  error.value.visible = false
  try {
    const { data } = await DataSyncService(
      proxy.$client
    ).updatePeriodicInterval(
      props.table.data_sync.id,
      payload.interval,
      payload.when
    )
    interval.value = data
  } catch (e) {
    setError(e)
  } finally {
    saving.value = false
  }
}
</script>
