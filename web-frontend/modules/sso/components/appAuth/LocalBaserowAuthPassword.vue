<template>
  <form class="app-auth-password" @submit.prevent="submit">
    <FormGroup :label="$t('field.emailAddress')" small-label required>
      <FormInput
        v-model="email"
        type="email"
        autocomplete="username"
        :disabled="loading"
      />
    </FormGroup>
    <FormGroup :label="$t('field.password')" small-label required>
      <FormInput
        v-model="password"
        type="password"
        autocomplete="current-password"
        :disabled="loading"
      />
    </FormGroup>
    <Button type="primary" full-width :loading="loading" :disabled="!canSubmit">
      {{ label }}
    </Button>
  </form>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps({
  authProvider: { type: Object, required: false, default: null },
  userSource: { type: Object, required: false, default: null },
  loginLabel: { type: String, required: false, default: '' },
  loading: { type: Boolean, required: false, default: false },
})
const emit = defineEmits(['login'])

const { t } = useI18n()
const email = ref('')
const password = ref('')

const canSubmit = computed(
  () => !props.loading && email.value !== '' && password.value !== ''
)
const label = computed(() => props.loginLabel || t('action.login'))

function submit() {
  if (canSubmit.value) {
    emit('login', { email: email.value, password: password.value })
  }
}
</script>
