<template>
  <a
    class="auth-provider-button"
    :class="{ 'auth-provider-button--small': small }"
    :href="href"
  >
    <img class="auth-provider-icon" :src="icon" alt="" />
    <span v-if="!small" class="auth-provider-button__label">
      {{ $t('loginButton.continueWith') }} {{ name }}
    </span>
    <span v-else class="auth-provider-button__label">{{ name }}</span>
  </a>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from '#app'
import { addQueryParamsToRedirectUrl } from '@baserow/modules/core/utils/url'

const props = defineProps({
  redirectUrl: { type: String, required: true },
  name: { type: String, required: true },
  icon: { type: String, required: true },
  small: { type: Boolean, required: false, default: false },
  invitation: { type: Object, required: false, default: null },
})

const route = useRoute()
const { locale } = useI18n()

// The language and the workspace invitation are carried through the login flow.
const href = computed(() =>
  addQueryParamsToRedirectUrl(props.redirectUrl, {
    language: locale.value,
    invitationToken: route.query.workspaceInvitationToken,
  })
)
</script>
