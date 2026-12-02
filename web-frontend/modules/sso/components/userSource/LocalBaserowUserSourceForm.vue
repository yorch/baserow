<template>
  <form @submit.prevent>
    <p class="margin-bottom-2">
      {{ $t('localBaserowUserSourceForm.description') }}
    </p>
    <FormGroup
      :label="$t('localBaserowUserSourceForm.tableLabel')"
      small-label
      required
      class="margin-bottom-2"
    >
      <Dropdown
        v-model="values.table_id"
        :placeholder="$t('localBaserowUserSourceForm.tablePlaceholder')"
        show-search
        fixed-items
        size="large"
      >
        <DropdownSection
          v-for="database in databases"
          :key="database.id"
          :title="`${database.name} (${database.id})`"
        >
          <DropdownItem
            v-for="table in supportedTables(database.tables)"
            :key="table.id"
            :name="table.name"
            :value="table.id"
            indented
          />
        </DropdownSection>
      </Dropdown>
    </FormGroup>
    <FormGroup
      v-for="field in fieldProperties"
      :key="field.property"
      :label="field.label"
      :small-label="true"
      :required="field.required"
      class="margin-bottom-2"
    >
      <Dropdown
        v-model="values[field.property]"
        :placeholder="field.placeholder"
        :disabled="!values.table_id"
        :show-search="false"
        fixed-items
        size="large"
      >
        <DropdownItem
          v-if="!field.required"
          :name="$t('localBaserowUserSourceForm.noFields')"
          :value="null"
        />
        <DropdownItem
          v-for="tableField in fieldsOf(field.types)"
          :key="tableField.id"
          :name="tableField.name"
          :value="tableField.id"
        />
      </Dropdown>
    </FormGroup>
  </form>
</template>

<script>
import form from '@baserow/modules/core/mixins/form'
import tableFields from '@baserow/modules/database/mixins/tableFields'
import {
  EMAIL_FIELD_TYPES,
  NAME_FIELD_TYPES,
  ROLE_FIELD_TYPES,
  supportedTables,
} from '@baserow/modules/sso/utils/localBaserowUserSource'

export default {
  name: 'LocalBaserowUserSourceForm',
  mixins: [form, tableFields],
  props: {
    application: { type: Object, required: true },
    integration: { type: Object, required: true },
  },
  data() {
    return {
      allowedValues: [
        'table_id',
        'email_field_id',
        'name_field_id',
        'role_field_id',
      ],
      values: {
        table_id: null,
        email_field_id: null,
        name_field_id: null,
        role_field_id: null,
      },
    }
  },
  computed: {
    databases() {
      return this.integration?.context_data?.databases || []
    },
    fieldProperties() {
      return [
        {
          property: 'email_field_id',
          label: this.$t('localBaserowUserSourceForm.emailFieldLabel'),
          placeholder: this.$t(
            'localBaserowUserSourceForm.emailFieldLabelPlaceholder'
          ),
          types: EMAIL_FIELD_TYPES,
          required: true,
        },
        {
          property: 'name_field_id',
          label: this.$t('localBaserowUserSourceForm.nameFieldLabel'),
          placeholder: this.$t(
            'localBaserowUserSourceForm.nameFieldPlaceholder'
          ),
          types: NAME_FIELD_TYPES,
          required: true,
        },
        {
          property: 'role_field_id',
          label: this.$t('localBaserowUserSourceForm.roleFieldLabel'),
          placeholder: this.$t(
            'localBaserowUserSourceForm.roleFieldPlaceholder'
          ),
          types: ROLE_FIELD_TYPES,
          required: false,
        },
      ]
    },
  },
  watch: {
    // The fields belong to the table, so a new table starts without them.
    'values.table_id'(newValue, oldValue) {
      if (oldValue !== null && newValue !== oldValue) {
        for (const { property } of this.fieldProperties) {
          this.values[property] = null
        }
      }
    },
  },
  methods: {
    getTableId() {
      return this.values.table_id
    },
    supportedTables,
    fieldsOf(types) {
      return this.tableFields.filter((field) => types.includes(field.type))
    },
  },
}
</script>
