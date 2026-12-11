<template>
  <div class="field-ai-sub-form">
    <SelectAIModelForm
      :database="database"
      :default-values="defaultValues"
      feature-type="ai_fields"
    />

    <FormGroup
      small-label
      required
      :label="$t('fieldAISubForm.outputTypeLabel')"
      class="margin-bottom-2"
    >
      <Dropdown
        :value="outputTypeName"
        class="dropdown--floating"
        :fixed-items="true"
        :show-search="false"
        @input="values.ai_output_type = $event"
      >
        <DropdownItem
          v-for="option in outputTypes"
          :key="option.getType()"
          :name="option.getName()"
          :value="option.getType()"
        />
      </Dropdown>
    </FormGroup>

    <FormGroup
      v-if="outputType.hasSelectOptions()"
      small-label
      required
      :label="$t('fieldAISubForm.choicesLabel')"
      :helper-text="$t('fieldAISubForm.choicesHelper')"
      class="margin-bottom-2"
    >
      <FieldSelectOptions
        ref="selectOptions"
        v-model="values.select_options"
      ></FieldSelectOptions>
    </FormGroup>

    <FormGroup
      small-label
      required
      :label="$t('fieldAISubForm.promptLabel')"
      :helper-text="$t('fieldAISubForm.promptHelper')"
      :error="promptTouched && !promptFilled"
      class="margin-bottom-2"
    >
      <DatabaseFormulaInput
        v-model="values.ai_prompt"
        :data-providers-allowed="['fields']"
        :placeholder="$t('fieldAISubForm.promptPlaceholder')"
        @input="onPromptInput"
      />
      <template #error>{{ $t('error.requiredField') }}</template>
    </FormGroup>

    <FormGroup
      v-if="fileFields.length > 0"
      small-label
      :label="$t('fieldAISubForm.fileFieldLabel')"
      :helper-text="$t('fieldAISubForm.fileFieldHelper')"
      class="margin-bottom-2"
    >
      <Dropdown
        v-model="values.ai_file_field_id"
        class="dropdown--floating"
        :fixed-items="true"
        :show-search="false"
      >
        <DropdownItem :name="$t('fieldAISubForm.noFileField')" :value="null" />
        <DropdownItem
          v-for="fileField in fileFields"
          :key="fileField.id"
          :name="fileField.name"
          :value="fileField.id"
        />
      </Dropdown>
    </FormGroup>

    <div v-if="outputType.hasRichText()" class="control margin-bottom-2">
      <div class="control__elements">
        <Checkbox v-model="values.long_text_enable_rich_text">{{
          $t('fieldAISubForm.enableRichText')
        }}</Checkbox>
      </div>
    </div>

    <div class="control margin-bottom-2">
      <div class="control__elements">
        <Checkbox v-model="values.ai_auto_update">{{
          $t('fieldAISubForm.autoUpdate')
        }}</Checkbox>
        <p class="control__helper-text">
          {{ $t('fieldAISubForm.autoUpdateHelper') }}
        </p>
      </div>
    </div>

    <div v-if="defaultValues.error" class="alert alert--simple alert--error">
      <div class="alert__content">{{ defaultValues.error }}</div>
    </div>
  </div>
</template>

<script>
import { markRaw, computed } from 'vue'
import form from '@baserow/modules/core/mixins/form'
import fieldSubForm from '@baserow/modules/database/mixins/fieldSubForm'
import SelectAIModelForm from '@baserow/modules/core/components/ai/SelectAIModelForm'
import FieldSelectOptions from '@baserow/modules/database/components/field/FieldSelectOptions'
import DatabaseFormulaInput from '@baserow/modules/database/components/field/DatabaseFormulaInput'

// The form is embedded in the field form, which drives its sub forms through
// the shared form mixin, so this one component keeps the options API.
export default {
  name: 'FieldAISubForm',
  components: { SelectAIModelForm, FieldSelectOptions, DatabaseFormulaInput },
  mixins: [form, fieldSubForm],
  provide() {
    return {
      workspace: this.database.workspace,
      formulaComponent: markRaw(DatabaseFormulaInput),
      dataProvidersAllowed: ['fields'],
      databaseFormulaContext: computed(() => this.formulaContext),
    }
  },
  data() {
    return {
      allowedValues: [
        'ai_output_type',
        'ai_prompt',
        'ai_file_field_id',
        'ai_auto_update',
        'long_text_enable_rich_text',
        'select_options',
      ],
      values: {
        ai_output_type: 'text',
        ai_prompt: { formula: '', mode: 'simple' },
        ai_file_field_id: null,
        ai_auto_update: false,
        // The column defaults to plain text, but a new AI field starts with
        // formatting enabled so the generated markdown can be formatted.
        long_text_enable_rich_text: true,
        select_options: [],
      },
      promptTouched: false,
    }
  },
  created() {
    // Start on a valid output type even when the sub form is mounted for a field
    // that was switched to this type and has no value yet.
    if (!this.values.ai_output_type) {
      this.values.ai_output_type = 'text'
    }
  },
  computed: {
    outputTypes() {
      return Object.values(this.$registry.getAll('aiFieldOutputType'))
    },
    outputType() {
      return this.$registry.get('aiFieldOutputType', this.outputTypeName)
    },
    /**
     * The form is reused when another field is switched to this type, so the value
     * arrives empty and the output type control would show nothing.
     */
    outputTypeName() {
      return this.values.ai_output_type || 'text'
    },
    fileFields() {
      return this.allFieldsInTable.filter(
        (field) =>
          field.type === 'file' ||
          this.$registry.get('field', field.type).canRepresentFiles(field)
      )
    },
    promptFilled() {
      return Boolean(this.values.ai_prompt?.formula)
    },
    formulaContext() {
      const context = {}
      Object.defineProperty(context, 'fields', {
        enumerable: true,
        get: () =>
          this.allFieldsInTable.filter(
            (field) =>
              field.id !== this.defaultValues.id &&
              !this.$registry.get('field', field.type).isWriteOnlyField(field)
          ),
      })
      return context
    },
  },
  methods: {
    onPromptInput() {
      this.promptTouched = true
    },
    isFormValid() {
      this.promptTouched = true
      if (!this.promptFilled) {
        return false
      }
      if (this.outputType.hasSelectOptions()) {
        const selectOptions = this.$refs.selectOptions
        selectOptions?.v$?.$touch()
        return !selectOptions?.v$?.$invalid
      }
      return true
    },
  },
}
</script>
