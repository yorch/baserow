<template>
  <Modal ref="modal" @hidden="$emit('hidden')">
    <h2 class="box__title">
      {{
        $t('updateSettingsAuthProviderModal.title', {
          name: type.getProviderName(authProvider),
        })
      }}
    </h2>
    <component
      :is="type.getAdminSettingsFormComponent()"
      ref="form"
      :auth-providers="authProviders"
      :auth-provider="authProvider"
      :auth-provider-type="type"
      :default-values="authProvider"
      @submit="update"
    >
      <div class="actions">
        <Button type="primary" :loading="loading" @click.prevent="submit">
          {{ $t('action.save') }}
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
  authProvider: { type: Object, required: true },
  authProviders: { type: Object, required: true },
})
const emit = defineEmits(['hidden'])

const { $store, $registry } = useNuxtApp()
const modal = ref(null)
const form = ref(null)
const loading = ref(false)

const type = computed(() =>
  $registry.get('authProvider', props.authProvider.type)
)

function submit() {
  form.value.submit()
}

async function update(values) {
  loading.value = true
  try {
    await $store.dispatch('authProviderAdmin/update', {
      authProvider: props.authProvider,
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
