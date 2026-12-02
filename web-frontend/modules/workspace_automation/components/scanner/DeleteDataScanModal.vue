<template>
  <Modal ref="modal" small>
    <h2 class="box__title">{{ $t('deleteDataScanModal.title') }}</h2>
    <p>{{ $t('deleteDataScanModal.confirmation') }}</p>
    <div class="actions">
      <div class="align-right">
        <Button type="secondary" @click="modal.hide()">
          {{ $t('action.cancel') }}
        </Button>
        <Button type="danger" :loading="loading" @click="remove">
          {{ $t('deleteDataScanModal.delete') }}
        </Button>
      </div>
    </div>
  </Modal>
</template>

<script setup>
import { ref } from 'vue'
import { useNuxtApp } from '#app'
import DataScannerService from '@baserow/modules/workspace_automation/services/dataScanner'
import { notifyIf } from '@baserow/modules/core/utils/error'

const emit = defineEmits(['deleted'])
const { $client } = useNuxtApp()
const service = DataScannerService($client)

const modal = ref(null)
const scan = ref(null)
const loading = ref(false)

async function remove() {
  loading.value = true
  try {
    await service.deleteScan(scan.value.id)
    modal.value.hide()
    emit('deleted')
  } catch (e) {
    notifyIf(e)
  } finally {
    loading.value = false
  }
}

defineExpose({
  show(target) {
    scan.value = target
    modal.value.show()
  },
})
</script>
