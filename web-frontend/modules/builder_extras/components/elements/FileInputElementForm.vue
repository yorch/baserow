<template>
  <form @submit.prevent @keydown.enter.prevent>
    <CustomStyleButton
      v-model="v$.values.styles.$model"
      style-key="input"
      :config-block-types="['input', 'typography']"
      :theme="builder.theme"
    />
    <FormGroup
      :label="$t('generalForm.labelTitle')"
      class="margin-bottom-2"
      small-label
      required
    >
      <InjectedFormulaInput
        v-model="v$.values.label.$model"
        :placeholder="$t('generalForm.labelPlaceholder')"
        :allowed-formats="allowedFormats"
      />
    </FormGroup>
    <FormGroup
      :label="
        $t('fileInputElementForm.defaultNameTitle', values.multiple ? 2 : 1)
      "
      class="margin-bottom-2"
      small-label
    >
      <InjectedFormulaInput
        v-model="v$.values.default_name.$model"
        :placeholder="$t('fileInputElementForm.defaultNamePlaceholder')"
      />
    </FormGroup>
    <FormGroup
      :label="
        $t('fileInputElementForm.defaultUrlTitle', values.multiple ? 2 : 1)
      "
      class="margin-bottom-2"
      small-label
    >
      <InjectedFormulaInput
        v-model="v$.values.default_url.$model"
        :placeholder="$t('fileInputElementForm.defaultUrlPlaceholder')"
      />
    </FormGroup>
    <FormGroup
      :label="$t('fileInputElementForm.helpTextTitle')"
      class="margin-bottom-2"
      small-label
    >
      <InjectedFormulaInput
        v-model="v$.values.help_text.$model"
        :placeholder="$t('fileInputElement.defaultHelpText')"
        :allowed-formats="allowedFormats"
      />
    </FormGroup>
    <FormGroup
      :label="$t('fileInputElementForm.required')"
      class="margin-bottom-2"
      small-label
      required
    >
      <Checkbox v-model="v$.values.required.$model"></Checkbox>
    </FormGroup>
    <FormGroup
      :label="$t('fileInputElementForm.multiple')"
      class="margin-bottom-2"
      small-label
      required
    >
      <Checkbox v-model="v$.values.multiple.$model"></Checkbox>
    </FormGroup>
    <FormGroup
      :label="$t('fileInputElementForm.preview')"
      class="margin-bottom-2"
      small-label
      required
    >
      <Checkbox v-model="v$.values.preview.$model"></Checkbox>
    </FormGroup>
    <FormGroup
      :label="$t('fileInputElementForm.fileTypes')"
      class="margin-bottom-2"
      small-label
    >
      <FormTextarea
        v-model="fileTypesText"
        :rows="3"
        :placeholder="$t('fileInputElementForm.fileTypesPlaceholder')"
      />
      <template #helper>{{
        $t('fileInputElementForm.fileTypesHelper')
      }}</template>
    </FormGroup>
    <FormGroup
      :label="$t('fileInputElementForm.maxFileSize')"
      small-label
      required
      :error-message="getFirstErrorMessage('max_filesize')"
    >
      <FormInput
        v-model="v$.values.max_filesize.$model"
        type="number"
        :to-value="(value) => parseInt(value)"
      >
        <template #suffix>MB</template>
      </FormInput>
    </FormGroup>
  </form>
</template>

<script>
import { useVuelidate } from '@vuelidate/core'
import {
  required,
  integer,
  minValue,
  maxValue,
  helpers,
} from '@vuelidate/validators'
import elementForm from '@baserow/modules/builder/mixins/elementForm'
import InjectedFormulaInput from '@baserow/modules/core/components/formula/InjectedFormulaInput.vue'
import CustomStyleButton from '@baserow/modules/builder/components/elements/components/forms/style/CustomStyleButton'
import { BASEROW_FORMULA_FORMATS } from '@baserow/modules/core/formula/constants'

export default {
  name: 'FileInputElementForm',
  components: { InjectedFormulaInput, CustomStyleButton },
  mixins: [elementForm],
  setup() {
    return { v$: useVuelidate() }
  },
  data() {
    return {
      allowedValues: [
        'label',
        'default_name',
        'default_url',
        'help_text',
        'required',
        'multiple',
        'preview',
        'allowed_filetypes',
        'max_filesize',
        'styles',
      ],
      values: {
        label: {},
        default_name: {},
        default_url: {},
        help_text: {},
        required: false,
        multiple: false,
        preview: false,
        allowed_filetypes: [],
        max_filesize: 5,
        styles: {},
      },
      allowedFormats: BASEROW_FORMULA_FORMATS,
    }
  },
  computed: {
    /** The accepted file types, one per line. */
    fileTypesText: {
      get() {
        return (this.values.allowed_filetypes || []).join('\n')
      },
      set(text) {
        this.values.allowed_filetypes = text
          .split('\n')
          .map((line) => line.trim())
          .filter(Boolean)
      },
    },
  },
  validations() {
    return {
      values: {
        label: {},
        default_name: {},
        default_url: {},
        help_text: {},
        required: {},
        multiple: {},
        preview: {},
        allowed_filetypes: {},
        styles: {},
        max_filesize: {
          required: helpers.withMessage(
            this.$t('error.requiredField'),
            required
          ),
          integer: helpers.withMessage(this.$t('error.integerField'), integer),
          minValue: helpers.withMessage(
            this.$t('error.minValueField', { min: 1 }),
            minValue(1)
          ),
          maxValue: helpers.withMessage(
            this.$t('error.maxValueField', { max: 100 }),
            maxValue(100)
          ),
        },
      },
    }
  },
}
</script>
