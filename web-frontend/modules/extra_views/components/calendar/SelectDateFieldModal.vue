<template>
  <Modal ref="modal">
    <h2 class="box__title">{{ $t('selectDateFieldModal.chooseDateField') }}</h2>
    <DateFieldSelectForm
      v-model="selected"
      :fields="fields"
      :loading="loading"
    />
    <div class="actions">
      <div class="align-right">
        <Button
          type="primary"
          size="large"
          :loading="loading"
          :disabled="loading || selected === null"
          @click="save"
        >
          {{ $t('selectDateFieldModal.save') }}
        </Button>
      </div>
    </div>
  </Modal>
</template>

<script setup>
import { ref } from 'vue'
import { useStore } from 'vuex'
import { notifyIf } from '@baserow/modules/core/utils/error'
import DateFieldSelectForm from '@baserow/modules/extra_views/components/calendar/DateFieldSelectForm'

const props = defineProps({
  view: { type: Object, required: true },
  fields: { type: Array, required: true },
  readOnly: { type: Boolean, required: false, default: false },
})

const store = useStore()
const modal = ref(null)
const selected = ref(props.view.date_field)
const loading = ref(false)

const save = async () => {
  loading.value = true
  try {
    await store.dispatch('view/update', {
      view: props.view,
      values: { date_field: selected.value },
      readOnly: props.readOnly,
    })
    modal.value.hide()
  } catch (error) {
    notifyIf(error, 'view')
  } finally {
    loading.value = false
  }
}
defineExpose({
  show: () => modal.value.show(),
  hide: () => modal.value.hide(),
})
</script>
