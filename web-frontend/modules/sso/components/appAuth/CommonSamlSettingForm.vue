<template>
  <div class="app-auth-provider-form">
    <FormGroup
      :label="$t('samlSettingsForm.domain')"
      :error-message="serverFieldError('domain')"
      small-label
      class="margin-bottom-2"
    >
      <FormInput
        v-model="values.domain"
        :placeholder="$t('samlSettingsForm.domainPlaceholder')"
        :error="Boolean(serverFieldError('domain'))"
        @focus="clearServerError('domain')"
      />
    </FormGroup>
    <FormGroup
      :label="$t('samlSettingsForm.metadata')"
      :error-message="serverFieldError('metadata')"
      small-label
      required
      class="margin-bottom-2"
    >
      <FormTextarea
        v-model="values.metadata"
        :placeholder="$t('samlSettingsForm.metadataPlaceholder')"
        :error="Boolean(serverFieldError('metadata'))"
        :rows="5"
        @focus="clearServerError('metadata')"
      />
    </FormGroup>
    <CopyableUrl
      v-for="url in relayStateUrls"
      :key="url"
      :label="$t('commonSamlSettingForm.relayStateTitle')"
      :value="url"
    />
    <p v-if="relayStateUrls.length === 0" class="margin-bottom-2">
      {{ $t('commonSamlSettingForm.addDomainNotice') }}
    </p>
    <CopyableUrl
      :label="$t('commonSamlSettingForm.acsTitle')"
      :value="acsUrl"
    />
    <FormGroup
      :label="$t('samlSettingsForm.emailAttrKey')"
      small-label
      class="margin-bottom-2"
    >
      <FormInput v-model="values.email_attr_key" />
    </FormGroup>
    <FormGroup
      :label="$t('samlSettingsForm.firstNameAttrKey')"
      small-label
      class="margin-bottom-2"
    >
      <FormInput v-model="values.first_name_attr_key" />
    </FormGroup>
    <FormGroup
      :label="$t('samlSettingsForm.lastNameAttrKey')"
      small-label
      class="margin-bottom-2"
    >
      <FormInput v-model="values.last_name_attr_key" />
    </FormGroup>
    <Alert type="info-neutral" minimal>
      {{ $t('samlSettingsForm.emailVerificationNotice') }}
    </Alert>
  </div>
</template>

<script>
import form from '@baserow/modules/core/mixins/form'
import CopyableUrl from '@baserow/modules/sso/components/forms/CopyableUrl'
import serverErrors from '@baserow/modules/sso/mixins/serverErrors'

export default {
  name: 'CommonSamlSettingForm',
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
        'domain',
        'metadata',
        'email_attr_key',
        'first_name_attr_key',
        'last_name_attr_key',
      ],
      values: {
        domain: null,
        metadata: '',
        email_attr_key: 'user.email',
        first_name_attr_key: 'user.first_name',
        last_name_attr_key: 'user.last_name',
      },
      serverErrors: {},
    }
  },
  computed: {
    acsUrl() {
      return `${this.$config.public.publicBackendUrl}/api/user-source/sso/saml/acs/`
    },
    /**
     * Where the identity provider sends the user back to: the published
     * domains of the application.
     */
    relayStateUrls() {
      if (!this.application) {
        return []
      }
      const protocol = new URL(this.$config.public.publicWebFrontendUrl)
        .protocol
      return this.$store.getters['domain/getDomains']
        .filter(
          ({ builder_id: builderId }) => builderId === this.application.id
        )
        .map(({ domain_name: name }) => `${protocol}//${name}`)
    },
  },
  methods: {
    serverErrorMessage(name, code) {
      if (name === 'domain') {
        return code === 'duplicate_domain'
          ? this.$t('samlSettingsForm.domainAlreadyExists')
          : this.$t('samlSettingsForm.invalidDomain')
      }
      if (name === 'metadata') {
        return this.$t('samlSettingsForm.invalidMetadata')
      }
      return this.$t('authProviderForm.invalidValue')
    },
    handleServerError(error) {
      return this.authProviderType.handleServerError(this, error)
    },
  },
}
</script>
