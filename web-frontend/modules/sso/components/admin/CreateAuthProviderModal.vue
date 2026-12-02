<template>
  <Modal ref="modal" @hidden="$emit('hidden')">
    <h2 class="box__title">
      {{ $t('createSettingsAuthProviderModal.title', { type: typeName }) }}
    </h2>
    <Error :error="error"></Error>
    <component
      :is="formComponent"
      ref="form"
      :auth-providers="authProviders"
      :auth-provider-type="type"
      @submit="create"
    >
      <div class="actions">
        <Button type="primary" :loading="loading" @click.prevent="submit">
          {{ $t('action.create') }}
        </Button>
      </div>
    </component>
  </Modal>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#app'
import { notifyIf } from '@baserow/modules/core/utils/error'

const props = defineProps({
  authProviderType: { type: String, required: true },
  authProviders: { type: Object, required: true },
})
const emit = defineEmits(['hidden'])

const { $store, $registry } = useNuxtApp()
const modal = ref(null)
const form = ref(null)
const loading = ref(false)
const error = ref(null)

const type = computed(() =>
  $registry.get('authProvider', props.authProviderType)
)
const typeName = computed(() => type.value.getName())
const formComponent = computed(() => type.value.getAdminSettingsFormComponent())

function submit() {
  form.value.submit()
}

async function create(values) {
  loading.value = true
  error.value = null
  try {
    await $store.dispatch('authProviderAdmin/create', {
      type: props.authProviderType,
      values,
    })
    modal.value.hide()
    emit('hidden')
  } catch (e) {
    if (!form.value.handleServerError(e)) {
      notifyIf(e, 'authProvider')
    }
  } finally {
    loading.value = false
  }
}

defineExpose({
  show: () => modal.value.show(),
  hide: () => modal.value.hide(),
})
</script>
