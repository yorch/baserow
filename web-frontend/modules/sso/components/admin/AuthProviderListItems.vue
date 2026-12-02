<template>
  <div class="auth-provider-items">
    <AuthProviderItem
      v-for="authProvider in authProviders"
      :key="authProvider.id"
      :auth-provider="authProvider"
      :auth-provider-type="authProviderType"
      @edit="$emit('edit', $event)"
      @delete="$emit('delete', $event)"
    />
  </div>
</template>

<script setup>
import AuthProviderItem from '@baserow/modules/sso/components/admin/AuthProviderItem'

defineProps({
  authProviderType: { type: Object, required: true },
  authProviders: { type: Array, required: true },
})
defineEmits(['edit', 'delete'])
</script>
