<template>
  <div class="auth__wrapper">
    <div class="auth__logo">
      <NuxtLink :to="{ name: 'index' }">
        <Logo />
      </NuxtLink>
    </div>
    <h1 class="auth__head-title">{{ $t('loginError.title') }} {{ message }}</h1>
    <p class="auth__head-text">{{ $t('loginError.help') }}</p>
    <div class="auth__head">
      <span class="auth__head-text">
        {{ $t('loginError.loginText') }}
        <NuxtLink :to="{ name: 'login' }">{{ $t('action.login') }}</NuxtLink>
      </span>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from '#app'

definePageMeta({
  name: 'login-error',
  layout: 'login',
  middleware: ['settings'],
})

const route = useRoute()
const { t, te } = useI18n()

const KNOWN_ERRORS = [
  'errorInvalidSamlRequest',
  'errorInvalidSamlResponse',
  'errorUserDeactivated',
  'errorProviderDoesNotExist',
  'errorAuthFlowError',
  'errorDifferentProvider',
  'errorUnverifiedEmail',
  'errorWorkspaceInvitationEmailMismatch',
  'errorSignupDisabled',
  'errorInvitationLinkInvalid',
]

// Only the known codes are translated, so that the query can't inject any text.
const message = computed(() => {
  const code = String(route.query.error || '')
  if (KNOWN_ERRORS.includes(code) && te(`loginError.${code}`)) {
    return t(`loginError.${code}`)
  }
  return t('loginError.defaultErrorMessage')
})
</script>
