<template>
  <div class="auth-provider-item">
    <img class="auth-provider-icon" :src="type.getIcon()" alt="" />
    <span class="auth-provider-item__name">
      {{ type.getProviderName(authProvider) }}
    </span>
    <img
      v-if="authProvider.is_verified"
      class="auth-provider-item__verified"
      :src="verifiedIcon"
      :title="$t('samlSettingsForm.providerIsVerified')"
      alt=""
    />
    <div class="auth-provider-item__actions">
      <SwitchInput
        :model-value="authProvider.enabled"
        :disabled="switchDisabled"
        :title="switchDisabled ? $t('authProviders.lastEnabledProvider') : ''"
        @update:model-value="toggle"
      />
      <a
        v-if="canEdit"
        ref="menuLink"
        class="auth-provider-item__menu"
        @click.prevent="context.toggle($event.currentTarget, 'bottom', 'right')"
      >
        <i class="iconoir-more-vert"></i>
      </a>
      <Context ref="context">
        <ul class="context__menu">
          <li class="context__menu-item">
            <a class="context__menu-item-link" @click.prevent="edit">
              <i class="context__menu-item-icon iconoir-edit-pencil"></i>
              {{ $t('editAuthProviderMenuContext.edit') }}
            </a>
          </li>
          <li class="context__menu-item">
            <a
              class="context__menu-item-link context__menu-item-link--delete"
              :class="{ disabled: deleteDisabled }"
              @click.prevent="remove"
            >
              <i class="context__menu-item-icon iconoir-bin"></i>
              {{ $t('editAuthProviderMenuContext.delete') }}
            </a>
          </li>
        </ul>
      </Context>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#app'
import { notifyIf } from '@baserow/modules/core/utils/error'
import verifiedIcon from '@baserow/modules/sso/assets/images/providers/verified.svg?url'

const props = defineProps({
  authProvider: { type: Object, required: true },
  authProviderType: { type: Object, required: true },
})
const emit = defineEmits(['edit', 'delete'])

const { $store, $registry } = useNuxtApp()
const context = ref(null)

const type = computed(() =>
  $registry.get('authProvider', props.authProvider.type)
)
// The password provider has no settings and can only be switched.
const canEdit = computed(() => props.authProvider.type !== 'password')
const isLastEnabled = computed(
  () =>
    props.authProvider.enabled &&
    $store.getters['authProviderAdmin/isOneProviderEnabled']
)
const switchDisabled = computed(() => isLastEnabled.value)
const deleteDisabled = computed(
  () =>
    isLastEnabled.value || !props.authProviderType.canDeleteExistingProviders
)

async function toggle(enabled) {
  try {
    await $store.dispatch('authProviderAdmin/setEnabled', {
      authProvider: props.authProvider,
      enabled,
    })
  } catch (error) {
    notifyIf(error, 'authProvider')
  }
}

function edit() {
  context.value.hide()
  emit('edit', props.authProvider)
}

function remove() {
  if (deleteDisabled.value) {
    return
  }
  context.value.hide()
  emit('delete', props.authProvider)
}
</script>
