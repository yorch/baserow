<template>
  <div class="app-auth-provider-form">
    <FormGroup
      :label="$t('oauthSettingsForm.providerName')"
      small-label
      required
      class="margin-bottom-2"
    >
      <FormInput
        v-model="values.name"
        :placeholder="$t('oauthSettingsForm.providerNamePlaceholder')"
      />
    </FormGroup>
    <FormGroup
      :label="$t('oauthSettingsForm.baseUrl')"
      :error-message="serverFieldError('base_url')"
      small-label
      required
      class="margin-bottom-2"
    >
      <FormInput
        v-model="values.base_url"
        :placeholder="$t('oauthSettingsForm.baseUrlPlaceholder')"
        :error="Boolean(serverFieldError('base_url'))"
        @focus="clearServerError('base_url')"
      />
    </FormGroup>
    <FormGroup
      :label="$t('oauthSettingsForm.clientId')"
      small-label
      required
      class="margin-bottom-2"
    >
      <FormInput
        v-model="values.client_id"
        :placeholder="$t('oauthSettingsForm.clientIdPlaceholder')"
      />
    </FormGroup>
    <FormGroup
      :label="$t('oauthSettingsForm.secret')"
      small-label
      required
      class="margin-bottom-2"
    >
      <FormInput
        v-model="values.secret"
        :placeholder="$t('oauthSettingsForm.secretPlaceholder')"
      />
    </FormGroup>
    <FormGroup small-label class="margin-bottom-2">
      <Checkbox v-model="values.use_id_token">
        {{ $t('oauthSettingsForm.useIdToken') }}
      </Checkbox>
    </FormGroup>
    <FormGroup
      :label="$t('oauthSettingsForm.emailAttrKey')"
      small-label
      class="margin-bottom-2"
    >
      <FormInput v-model="values.email_attr_key" />
    </FormGroup>
    <FormGroup
      :label="$t('oauthSettingsForm.firstNameAttrKey')"
      small-label
      class="margin-bottom-2"
    >
      <FormInput v-model="values.first_name_attr_key" />
    </FormGroup>
    <FormGroup
      :label="$t('oauthSettingsForm.lastNameAttrKey')"
      small-label
      class="margin-bottom-2"
    >
      <FormInput v-model="values.last_name_attr_key" />
    </FormGroup>
    <p class="margin-bottom-1">
      {{ $t('commonOidcSettingForm.callbackHelperText') }}
    </p>
    <CopyableUrl
      v-if="callbackUrl"
      :label="$t('commonOidcSettingForm.callbackTitle')"
      :value="callbackUrl"
    />
    <Alert type="info-neutral" minimal>
      {{ $t('oauthSettingsForm.emailVerificationNotice') }}
    </Alert>
  </div>
</template>

<script>
import form from '@baserow/modules/core/mixins/form'
import CopyableUrl from '@baserow/modules/sso/components/forms/CopyableUrl'
import serverErrors from '@baserow/modules/sso/mixins/serverErrors'

export default {
  name: 'CommonOIDCSettingForm',
  components: { CopyableUrl },
  mixins: [form, serverErrors],
  props: {
    application: { type: Object, required: false, default: null },
    integration: { type: Object, required: false, default: null },
    userSource: { type: Object, required: false, default: null },
    authProviders: { type: Object, required: false, default: () => ({}) },
    authProvider: { type: Object, required: false, default: () => ({}) },
    authProviderType: { type: Object, required: true },
    excludedForm: { type: Boolean, required: false, default: false },
  },
  emits: ['values-changed', 'delete'],
  data() {
    return {
      allowedValues: [
        'name',
        'base_url',
        'client_id',
        'secret',
        'use_id_token',
        'email_attr_key',
        'first_name_attr_key',
        'last_name_attr_key',
      ],
      values: {
        name: '',
        base_url: '',
        client_id: '',
        secret: '',
        use_id_token: false,
        email_attr_key: 'email',
        first_name_attr_key: 'name',
        last_name_attr_key: '',
      },
      serverErrors: {},
    }
  },
  computed: {
    callbackUrl() {
      if (!this.userSource?.uid) {
        return ''
      }
      return (
        `${this.$config.public.publicBackendUrl}/api/user-source/` +
        `${this.userSource.uid}/sso/oauth2/openid_connect/callback/`
      )
    },
  },
  methods: {
    serverErrorMessage(name, code) {
      if (name === 'base_url') {
        return code === 'duplicate_url'
          ? this.$t('oauthSettingsForm.duplicateBaseUrl')
          : this.$t('oauthSettingsForm.invalidBaseUrl')
      }
      return this.$t('authProviderForm.invalidValue')
    },
    handleServerError(error) {
      return this.authProviderType.handleServerError(this, error)
    },
  },
}
</script>
