<template>
  <form @submit.prevent="submit">
    <FormGroup
      :label="$t('samlSettingsForm.domain')"
      :error-message="fieldError('domain')"
      small-label
      required
      class="margin-bottom-2"
    >
      <FormInput
        v-model="v$.values.domain.$model"
        :placeholder="$t('samlSettingsForm.domainPlaceholder')"
        :error="Boolean(fieldError('domain'))"
        size="large"
        @focus="clearServerError('domain')"
      />
    </FormGroup>
    <FormGroup
      :label="$t('samlSettingsForm.metadata')"
      :error-message="fieldError('metadata')"
      small-label
      required
      class="margin-bottom-2"
    >
      <FormTextarea
        v-model="v$.values.metadata.$model"
        :placeholder="$t('samlSettingsForm.metadataPlaceholder')"
        :error="Boolean(fieldError('metadata'))"
        :rows="6"
        @focus="clearServerError('metadata')"
      />
    </FormGroup>
    <CopyableUrl
      :label="$t('samlSettingsForm.relayStateUrl')"
      :value="relayStateUrl"
    />
    <CopyableUrl :label="$t('samlSettingsForm.acsUrl')" :value="acsUrl" />

    <a class="saml-settings-form__attrs-toggle" @click="attrsOpen = !attrsOpen">
      {{ $t('samlSettingsForm.samlResponseSettings') }}
      <Badge rounded>{{
        hasCustomAttrs
          ? $t('samlSettingsForm.customAttrs')
          : $t('samlSettingsForm.defaultAttrs')
      }}</Badge>
      <i
        :class="attrsOpen ? 'iconoir-nav-arrow-up' : 'iconoir-nav-arrow-down'"
      />
    </a>
    <div v-if="attrsOpen" class="saml-settings-form__attrs">
      <FormGroup
        :label="$t('samlSettingsForm.emailAttrKey')"
        :helper-text="$t('samlSettingsForm.emailAttrKeyHelper')"
        :error-message="fieldError('email_attr_key')"
        small-label
        required
        class="margin-bottom-2"
      >
        <FormInput v-model="v$.values.email_attr_key.$model" />
      </FormGroup>
      <FormGroup
        :label="$t('samlSettingsForm.firstNameAttrKey')"
        :helper-text="$t('samlSettingsForm.firstNameAttrKeyHelper')"
        :error-message="fieldError('first_name_attr_key')"
        small-label
        required
        class="margin-bottom-2"
      >
        <FormInput v-model="v$.values.first_name_attr_key.$model" />
      </FormGroup>
      <FormGroup
        :label="$t('samlSettingsForm.lastNameAttrKey')"
        :helper-text="$t('samlSettingsForm.lastNameAttrKeyHelper')"
        :error-message="fieldError('last_name_attr_key')"
        small-label
        class="margin-bottom-2"
      >
        <FormInput v-model="values.last_name_attr_key" />
      </FormGroup>
    </div>

    <Alert type="info-neutral" minimal class="margin-top-2">
      {{ $t('samlSettingsForm.emailVerificationNotice') }}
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

export const DEFAULT_ATTRS = {
  email_attr_key: 'user.email',
  first_name_attr_key: 'user.first_name',
  last_name_attr_key: 'user.last_name',
}

const DOMAIN_REGEX =
  /^(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))+$/

export default {
  name: 'SamlSettingsForm',
  components: { CopyableUrl },
  mixins: [authProviderForm, serverErrors],
  setup() {
    return { v$: useVuelidate({ $lazy: true }) }
  },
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
        domain: '',
        metadata: '',
        ...DEFAULT_ATTRS,
      },
      attrsOpen: false,
    }
  },
  computed: {
    relayStateUrl() {
      return `${this.$config.public.publicWebFrontendUrl}/all-workspaces`
    },
    acsUrl() {
      return `${this.$config.public.publicBackendUrl}/api/sso/saml/acs/`
    },
    hasCustomAttrs() {
      return Object.keys(DEFAULT_ATTRS).some(
        (key) => this.values[key] !== DEFAULT_ATTRS[key]
      )
    },
    otherDomains() {
      return (this.authProviders.saml || [])
        .filter(({ id }) => id !== this.authProvider.id)
        .map(({ domain }) => domain)
    },
  },
  validations() {
    return {
      values: {
        domain: {
          required: helpers.withMessage(
            this.$t('error.inputRequired'),
            required
          ),
          valid: helpers.withMessage(
            this.$t('samlSettingsForm.invalidDomain'),
            (value) => !value || DOMAIN_REGEX.test(value)
          ),
          unique: helpers.withMessage(
            this.$t('samlSettingsForm.domainAlreadyExists'),
            (value) => !this.otherDomains.includes(value)
          ),
        },
        metadata: {
          required: helpers.withMessage(
            this.$t('error.inputRequired'),
            required
          ),
        },
        email_attr_key: {
          required: helpers.withMessage(
            this.$t('error.inputRequired'),
            required
          ),
        },
        first_name_attr_key: {
          required: helpers.withMessage(
            this.$t('error.inputRequired'),
            required
          ),
        },
      },
    }
  },
  methods: {
    fieldError(name) {
      return this.getFirstErrorMessage(name) || this.serverFieldError(name)
    },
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
    async submit() {
      if (!(await this.v$.$validate())) {
        return
      }
      this.$emit('submit', this.values)
    },
  },
}
</script>
