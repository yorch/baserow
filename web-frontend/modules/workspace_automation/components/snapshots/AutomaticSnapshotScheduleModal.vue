<template>
  <Modal ref="modal" @hidden="$emit('hidden')">
    <h2 class="box__title">{{ title }}</h2>
    <Error :error="error" />
    <AutomaticSnapshotScheduleForm
      :key="formKey"
      :schedule="schedule"
      :min-interval-minutes="minIntervalMinutes"
      :loading="loading"
      @submit="$emit('submit', $event)"
    />
  </Modal>
</template>

<script setup>
import { ref } from 'vue'
import AutomaticSnapshotScheduleForm from '@baserow/modules/workspace_automation/components/snapshots/AutomaticSnapshotScheduleForm'

defineProps({
  title: { type: String, required: true },
  schedule: { type: Object, required: false, default: null },
  minIntervalMinutes: { type: Number, required: false, default: 60 },
  loading: { type: Boolean, required: false, default: false },
  error: { type: Object, required: false, default: null },
})
defineEmits(['submit', 'hidden'])

const modal = ref(null)
const formKey = ref(0)

defineExpose({
  show() {
    // Recreates the form so it starts from the current schedule.
    formKey.value += 1
    modal.value.show()
  },
  hide() {
    modal.value.hide()
  },
})
</script>
