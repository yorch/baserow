<template>
  <div class="app-auth-provider-form">
    <FormGroup
      :label="$t('localBaserowPasswordAppAuthProviderForm.passwordFieldLabel')"
      :error-message="serverFieldError('password_field_id')"
      small-label
      required
    >
      <Dropdown
        v-model="values.password_field_id"
        :disabled="!userSource.table_id"
        :error="Boolean(serverFieldError('password_field_id'))"
        :show-search="false"
        fixed-items
        size="large"
        @input="clearServerError('password_field_id')"
      >
        <DropdownItem
          v-for="field in passwordFields"
          :key="field.id"
          :name="field.name"
          :value="field.id"
        />
        <template v-if="passwordFields.length === 0" #emptyState>
          {{ $t('localBaserowPasswordAppAuthProviderForm.noFields') }}
        </template>
      </Dropdown>
    </FormGroup>
  </div>
</template>

<script>
import form from '@baserow/modules/core/mixins/form'
import tableFields from '@baserow/modules/database/mixins/tableFields'
import serverErrors from '@baserow/modules/sso/mixins/serverErrors'
import {
  PASSWORD_FIELD_TYPES,
  filterFieldsByTypes,
} from '@baserow/modules/sso/utils/localBaserowUserSource'

export default {
  name: 'LocalBaserowPasswordAppAuthProviderForm',
  mixins: [form, tableFields, serverErrors],
  props: {
    application: { type: Object, required: false, default: null },
    integration: { type: Object, required: false, default: null },
    userSource: { type: Object, required: true },
    authProviders: { type: Object, required: false, default: () => ({}) },
    authProvider: { type: Object, required: false, default: () => ({}) },
    authProviderType: { type: Object, required: true },
    excludedForm: { type: Boolean, required: false, default: false },
  },
  emits: ['values-changed', 'delete'],
  data() {
    return {
      allowedValues: ['password_field_id'],
      values: { password_field_id: null },
      serverErrors: {},
    }
  },
  computed: {
    passwordFields() {
      return filterFieldsByTypes(this.tableFields, PASSWORD_FIELD_TYPES)
    },
  },
  watch: {
    // The password field is one of the fields of the table of the user source.
    'userSource.table_id'(newValue, oldValue) {
      if (oldValue && newValue !== oldValue) {
        this.values.password_field_id = null
      }
    },
  },
  methods: {
    getTableId() {
      return this.userSource?.table_id || null
    },
    serverErrorMessage(name, code) {
      return this.$t('authProviderForm.invalidValue')
    },
    handleServerError(error) {
      return this.authProviderType.handleServerError(this, error)
    },
  },
}
</script>
