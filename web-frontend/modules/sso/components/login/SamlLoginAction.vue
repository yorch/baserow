<template>
  <NuxtLink :to="to">
    {{ $t('loginWithSaml.signInWithSaml') }}
  </NuxtLink>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from '#app'

const props = defineProps({
  options: { type: Object, required: false, default: () => ({}) },
  invitation: { type: Object, required: false, default: null },
  original: { type: String, required: false, default: null },
})

const route = useRoute()

const to = computed(() => {
  const query = {}
  if (props.original) {
    query.original = props.original
  }
  if (route.query.workspaceInvitationToken) {
    query.workspaceInvitationToken = route.query.workspaceInvitationToken
  }
  return { name: 'login-saml', query }
})
</script>
