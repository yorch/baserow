<template>
  <form @submit.prevent="submit">
    <FormGroup
      :label="$t('oauthSettingsForm.providerName')"
      :error-message="fieldError('name')"
      small-label
      required
      class="margin-bottom-2"
    >
      <FormInput
        v-model="v$.values.name.$model"
        :placeholder="$t('oauthSettingsForm.providerNamePlaceholder')"
        :error="Boolean(fieldError('name'))"
        size="large"
      />
    </FormGroup>
    <FormGroup
      v-if="showBaseUrl"
      :label="$t('oauthSettingsForm.baseUrl')"
      :error-message="fieldError('base_url')"
      small-label
      required
      class="margin-bottom-2"
    >
      <FormInput
        v-model="v$.values.base_url.$model"
        :placeholder="$t('oauthSettingsForm.baseUrlPlaceholder')"
        :error="Boolean(fieldError('base_url'))"
        size="large"
        @focus="clearServerError('base_url')"
      />
    </FormGroup>
    <FormGroup
      :label="$t('oauthSettingsForm.clientId')"
      :error-message="fieldError('client_id')"
      small-label
      required
      class="margin-bottom-2"
    >
      <FormInput
        v-model="v$.values.client_id.$model"
        :placeholder="$t('oauthSettingsForm.clientIdPlaceholder')"
        :error="Boolean(fieldError('client_id'))"
        size="large"
      />
    </FormGroup>
    <FormGroup
      :label="$t('oauthSettingsForm.secret')"
      :error-message="fieldError('secret')"
      small-label
      required
      class="margin-bottom-2"
    >
      <FormInput
        v-model="v$.values.secret.$model"
        :placeholder="$t('oauthSettingsForm.secretPlaceholder')"
        :error="Boolean(fieldError('secret'))"
        size="large"
      />
    </FormGroup>
    <CopyableUrl
      :label="$t('oauthSettingsForm.callbackUrl')"
      :value="callbackUrl"
    />

    <template v-if="showResponseSettings">
      <FormGroup small-label class="margin-bottom-2">
        <Checkbox v-model="values.use_id_token">
          {{ $t('oauthSettingsForm.useIdToken') }}
        </Checkbox>
      </FormGroup>
      <a
        class="oauth-settings-form__attrs-toggle"
        @click="attrsOpen = !attrsOpen"
      >
        {{ $t('oauthSettingsForm.responseSettings') }}
        <Badge rounded>{{
          hasCustomAttrs
            ? $t('oauthSettingsForm.customAttrs')
            : $t('oauthSettingsForm.defaultAttrs')
        }}</Badge>
        <i
          :class="attrsOpen ? 'iconoir-nav-arrow-up' : 'iconoir-nav-arrow-down'"
        />
      </a>
      <div v-if="attrsOpen" class="oauth-settings-form__attrs">
        <FormGroup
          :label="$t('oauthSettingsForm.emailAttrKey')"
          :helper-text="$t('oauthSettingsForm.emailAttrKeyHelper')"
          small-label
          required
          class="margin-bottom-2"
        >
          <FormInput v-model="v$.values.email_attr_key.$model" />
        </FormGroup>
        <FormGroup
          :label="$t('oauthSettingsForm.firstNameAttrKey')"
          :helper-text="$t('oauthSettingsForm.firstNameAttrKeyHelper')"
          small-label
          required
          class="margin-bottom-2"
        >
          <FormInput v-model="v$.values.first_name_attr_key.$model" />
        </FormGroup>
        <FormGroup
          :label="$t('oauthSettingsForm.lastNameAttrKey')"
          :helper-text="$t('oauthSettingsForm.lastNameAttrKeyHelper')"
          small-label
          class="margin-bottom-2"
        >
          <FormInput v-model="values.last_name_attr_key" />
        </FormGroup>
      </div>
    </template>

    <Alert type="info-neutral" minimal class="margin-top-2">
      {{ $t('oauthSettingsForm.emailVerificationNotice') }}
    </Alert>
    <slot></slot>
  </form>
</template>

<script>
import { useVuelidate } from '@vuelidate/core'
import { required, helpers } from '@vuelidate/validators'
import authProviderForm from '@baserow/modules/core/mixins/authProviderForm'
import CopyableUrl from '@baserow/modules/sso/components/forms/CopyableUrl'
import serverErrors from '@baserow/modules/sso/mixins/serverErrors'
import { isValidURLWithHttpScheme } from '@baserow/modules/core/utils/string'

export const DEFAULT_OIDC_ATTRS = {
  email_attr_key: 'email',
  first_name_attr_key: 'name',
  last_name_attr_key: '',
}

/**
 * The settings form of the OAuth2 providers. The GitLab and the OpenID Connect
 * forms extend it to show the URL of the provider and the response settings.
 */
export default {
  name: 'OAuth2SettingsForm',
  components: { CopyableUrl },
  mixins: [authProviderForm, serverErrors],
  setup() {
    return { v$: useVuelidate({ $lazy: true }) }
  },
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
        ...DEFAULT_OIDC_ATTRS,
      },
      attrsOpen: false,
    }
  },
  computed: {
    showBaseUrl() {
      return false
    },
    showResponseSettings() {
      return false
    },
    callbackUrl() {
      const id =
        this.authProvider?.id ||
        this.$store.getters['authProviderAdmin/getNextProviderId']
      return `${this.$config.public.publicBackendUrl}/api/sso/oauth2/callback/${id}/`
    },
    hasCustomAttrs() {
      return Object.keys(DEFAULT_OIDC_ATTRS).some(
        (key) => this.values[key] !== DEFAULT_OIDC_ATTRS[key]
      )
    },
  },
  validations() {
    const requiredRule = helpers.withMessage(
      this.$t('error.inputRequired'),
      required
    )
    const values = {
      name: { required: requiredRule },
      client_id: { required: requiredRule },
      secret: { required: requiredRule },
    }
    if (this.showBaseUrl) {
      values.base_url = {
        required: requiredRule,
        valid: helpers.withMessage(
          this.$t('oauthSettingsForm.invalidBaseUrl'),
          (value) => !value || isValidURLWithHttpScheme(value)
        ),
      }
    }
    if (this.showResponseSettings) {
      values.email_attr_key = { required: requiredRule }
      values.first_name_attr_key = { required: requiredRule }
    }
    return { values }
  },
  methods: {
    fieldError(name) {
      return this.getFirstErrorMessage(name) || this.serverFieldError(name)
    },
    serverErrorMessage(name, code) {
      if (name === 'base_url') {
        return code === 'duplicate_url'
          ? this.$t('oauthSettingsForm.duplicateBaseUrl')
          : this.$t('oauthSettingsForm.invalidBaseUrl')
      }
      return this.$t('authProviderForm.invalidValue')
    },
    getFormValues() {
      const values = { ...this.values }
      if (!this.showBaseUrl) {
        delete values.base_url
      }
      if (!this.showResponseSettings) {
        for (const key of [
          'use_id_token',
          ...Object.keys(DEFAULT_OIDC_ATTRS),
        ]) {
          delete values[key]
        }
      }
      return values
    },
    async submit() {
      if (!(await this.v$.$validate())) {
        return
      }
      this.$emit('submit', this.getFormValues())
    },
  },
}
</script>
