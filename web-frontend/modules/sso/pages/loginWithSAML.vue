<template>
  <div class="auth__wrapper">
    <div class="auth__logo">
      <NuxtLink :to="{ name: 'index' }">
        <Logo />
      </NuxtLink>
    </div>
    <h1 class="auth__head-title">{{ $t('loginWithSaml.signInWithSaml') }}</h1>

    <p v-if="redirecting" class="auth__head-text">
      {{ $t('loginWithSaml.redirecting') }}
    </p>
    <form v-else @submit.prevent="submit">
      <Alert v-if="errorMessage" type="error" minimal class="margin-bottom-2">
        {{ errorMessage }}
      </Alert>
      <FormGroup
        :label="$t('field.emailAddress')"
        small-label
        required
        class="mb-32"
      >
        <FormInput
          v-model="email"
          type="email"
          size="large"
          :error="Boolean(errorMessage)"
          :placeholder="$t('login.emailPlaceholder')"
          @focus="errorMessage = ''"
        />
      </FormGroup>
      <div class="auth__action mb-32">
        <Button
          type="primary"
          full-width
          size="large"
          :loading="loading"
          :disabled="loading || !email"
        >
          {{ $t('loginWithSaml.continueWithSaml') }}
        </Button>
      </div>
      <ul v-if="passwordLoginEnabled" class="auth__action-links">
        <li class="auth__action-link">
          {{ $t('loginWithSaml.loginText') }}
          <NuxtLink :to="{ name: 'login', query: loginQuery }">
            {{ $t('action.login') }}
          </NuxtLink>
        </li>
      </ul>
    </form>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useNuxtApp, useRoute } from '#app'
import samlAuthProviderService from '@baserow/modules/sso/services/samlAuthProvider'
import { addQueryParamsToRedirectUrl } from '@baserow/modules/core/utils/url'

definePageMeta({
  name: 'login-saml',
  layout: 'login',
  middleware: ['settings'],
})

const { $store, $client } = useNuxtApp()
const route = useRoute()
const { t, locale } = useI18n()

const email = ref('')
const loading = ref(false)
const redirecting = ref(false)
const errorMessage = ref('')

const original = computed(() => route.query.original || null)
const invitationToken = computed(
  () => route.query.workspaceInvitationToken || null
)
const loginQuery = computed(() => {
  const query = {}
  if (original.value) query.original = original.value
  if (invitationToken.value) {
    query.workspaceInvitationToken = invitationToken.value
  }
  return query
})
const passwordLoginEnabled = computed(
  () => $store.getters['authProvider/getPasswordLoginEnabled']
)

/**
 * Adds what has to be carried through the login flow to the URL of the backend.
 */
function withFlowParams(url) {
  return addQueryParamsToRedirectUrl(url, {
    language: locale.value,
    original: original.value,
    invitationToken: invitationToken.value,
  })
}

async function submit() {
  loading.value = true
  errorMessage.value = ''
  try {
    const { data } = await samlAuthProviderService($client).getLoginUrl(
      email.value,
      original.value
    )
    redirecting.value = true
    window.location.href = withFlowParams(data.redirect_url)
  } catch {
    errorMessage.value = t('loginWithSaml.requestError')
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  if (!$store.getters['authProvider/areLoginOptionsLoaded']) {
    await $store.dispatch('authProvider/fetchLoginOptions')
  }
  const options = $store.getters['authProvider/getLoginOptionsForType']('saml')
  // A single provider doesn't need to know the domain, so there is nothing to ask.
  if (options && !options.domain_required && options.default_redirect_url) {
    redirecting.value = true
    window.location.href = withFlowParams(options.default_redirect_url)
  }
})
</script>
