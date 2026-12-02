<template>
  <Button type="secondary" full-width @click="redirect">
    {{ label }}
  </Button>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useNuxtApp } from '#app'

const props = defineProps({
  authProvider: { type: Object, required: true },
  userSource: { type: Object, required: true },
  loginLabel: { type: String, required: false, default: '' },
})

const { t } = useI18n()
const { $config, $registry } = useNuxtApp()

const label = computed(() =>
  t('oidcAuthLink.placeholderWithOIDC', {
    login: props.loginLabel || t('action.login'),
    provider: props.authProvider.name,
  })
)

function redirect() {
  const uid = $registry
    .get('userSource', props.userSource.type)
    .genUid(props.userSource)
  const url = new URL(
    `${$config.public.publicBackendUrl}/api/user-source/${uid}` +
      '/sso/oauth2/openid_connect/login/'
  )
  url.searchParams.set('iss', props.authProvider.base_url)
  url.searchParams.set('original', window.location.href)
  window.location.href = url.toString()
}
</script>
