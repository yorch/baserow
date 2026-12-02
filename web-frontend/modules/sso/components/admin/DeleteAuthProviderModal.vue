<template>
  <ConfirmModal
    ref="modal"
    :title="$t('deleteAuthProviderModal.title', { name })"
    :message="$t('deleteAuthProviderModal.comment', { type: typeName })"
    :confirm-label="$t('action.delete')"
    :loading="loading"
    danger
    @hidden="$emit('hidden')"
    @confirm="confirm"
  />
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#app'
import ConfirmModal from '@baserow/modules/core/components/modals/ConfirmModal'
import { notifyIf } from '@baserow/modules/core/utils/error'

const props = defineProps({
  authProvider: { type: Object, required: true },
})
const emit = defineEmits(['hidden'])

const { $store, $registry } = useNuxtApp()
const modal = ref(null)
const loading = ref(false)

const type = computed(() =>
  $registry.get('authProvider', props.authProvider.type)
)
const name = computed(() => type.value.getProviderName(props.authProvider))
const typeName = computed(() => type.value.getName())

async function confirm() {
  loading.value = true
  try {
    await $store.dispatch('authProviderAdmin/delete', props.authProvider)
    modal.value.hide()
    emit('hidden')
  } catch (e) {
    notifyIf(e, 'authProvider')
  } finally {
    loading.value = false
  }
}

defineExpose({
  show: () => modal.value.show(),
  hide: () => modal.value.hide(),
})
</script>
