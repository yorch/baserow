<template>
  <div class="app-auth-link">
    <template v-if="askEmail">
      <FormGroup :label="$t('samlAuthLink.provideEmail')" small-label required>
        <FormInput
          v-model="email"
          type="email"
          :placeholder="$t('samlAuthLink.emailPlaceholder')"
          @keydown.enter.prevent="redirect"
        />
      </FormGroup>
      <Button type="primary" full-width :disabled="!email" @click="redirect">
        {{ label }}
      </Button>
    </template>
    <Button v-else type="secondary" full-width @click="redirect">
      {{ label }}
    </Button>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useNuxtApp } from '#app'

const props = defineProps({
  // The SAML providers of the user source that are configured.
  authProviders: { type: Array, required: true },
  userSource: { type: Object, required: true },
  loginLabel: { type: String, required: false, default: '' },
})

const { t } = useI18n()
const { $config, $registry } = useNuxtApp()
const email = ref('')

// Several providers are told apart by the domain of the email address.
const askEmail = computed(() => props.authProviders.length > 1)
const label = computed(() =>
  t('samlAuthLink.placeholderWithSaml', {
    login: props.loginLabel || t('action.login'),
  })
)

function redirect() {
  const uid = $registry
    .get('userSource', props.userSource.type)
    .genUid(props.userSource)
  const url = new URL(
    `${$config.public.publicBackendUrl}/api/user-source/${uid}/sso/saml/login/`
  )
  url.searchParams.set('original', window.location.href)
  if (askEmail.value) {
    url.searchParams.set('email', email.value)
  }
  window.location.href = url.toString()
}
</script>
