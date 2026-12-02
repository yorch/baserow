<template>
  <form @submit.prevent>
    <FormGroup
      class="margin-bottom-2"
      :label="$t('coreCodeServiceForm.codeLabel')"
      required
      small-label
    >
      <FormTextarea
        v-model="values.code"
        class="core-code-service-form__code"
        :rows="expanded ? 24 : 8"
        :placeholder="$t('coreCodeServiceForm.codePlaceholder')"
        spellcheck="false"
      />
      <template #helper>{{
        $t('coreCodeServiceForm.codeHelperText')
      }}</template>
      <template #after-input>
        <ButtonText
          :icon="expanded ? 'iconoir-collapse' : 'iconoir-expand'"
          size="small"
          @click="expanded = !expanded"
        >
          {{
            expanded
              ? $t('coreCodeServiceForm.collapseCode')
              : $t('coreCodeServiceForm.editCode')
          }}
        </ButtonText>
      </template>
    </FormGroup>

    <div class="core-code-service-form__injections-title">
      {{ $t('coreCodeServiceForm.injectionsLabel') }}
    </div>
    <div
      v-for="(injection, index) in values.injections"
      :key="index"
      class="core-code-service-form__injection"
    >
      <FormGroup
        class="margin-bottom-2"
        :label="$t('coreCodeServiceForm.injectionName')"
        small-label
        required
        :error-message="getNameError(injection.name)"
      >
        <FormInput
          :model-value="injection.name"
          :placeholder="$t('coreCodeServiceForm.injectionNamePlaceholder')"
          @update:model-value="updateInjection(index, { name: $event })"
        />
      </FormGroup>
      <FormGroup
        class="margin-bottom-2"
        :label="$t('coreCodeServiceForm.injectionValue')"
        small-label
      >
        <InjectedFormulaInput
          :model-value="injection.formula"
          :placeholder="$t('coreCodeServiceForm.injectionValuePlaceholder')"
          @update:model-value="updateInjection(index, { formula: $event })"
        />
      </FormGroup>
      <ButtonText
        icon="iconoir-bin"
        size="small"
        type="secondary"
        @click="removeInjection(index)"
      >
        {{ $t('coreCodeServiceForm.removeInjection') }}
      </ButtonText>
    </div>
    <ButtonText icon="iconoir-plus" type="secondary" @click="addInjection">
      {{ $t('coreCodeServiceForm.addInjection') }}
    </ButtonText>
  </form>
</template>

<script>
import { useVuelidate } from '@vuelidate/core'
import { helpers } from '@vuelidate/validators'
import form from '@baserow/modules/core/mixins/form'
import InjectedFormulaInput from '@baserow/modules/core/components/formula/InjectedFormulaInput'
import {
  DEFAULT_CODE,
  getInjectionNameError,
} from '@baserow/modules/builder_extras/utils/code'

export default {
  name: 'CoreCodeServiceForm',
  components: { InjectedFormulaInput },
  mixins: [form],
  setup() {
    return { v$: useVuelidate() }
  },
  data() {
    return {
      allowedValues: ['code', 'injections'],
      values: {
        code: DEFAULT_CODE,
        injections: [],
      },
      expanded: false,
    }
  },
  methods: {
    getNameError(name) {
      const error = getInjectionNameError(name)
      return error ? this.$t(error) : ''
    },
    updateInjection(index, changes) {
      this.values.injections = this.values.injections.map((injection, i) =>
        i === index ? { ...injection, ...changes } : injection
      )
    },
    addInjection() {
      this.values.injections = [
        ...this.values.injections,
        { name: '', formula: {} },
      ]
    },
    removeInjection(index) {
      this.values.injections = this.values.injections.filter(
        (_, i) => i !== index
      )
    },
  },
  validations() {
    return {
      values: {
        code: {},
        injections: {
          validNames: helpers.withMessage(
            this.$t('coreCodeServiceForm.invalidInjectionName'),
            (injections) =>
              (injections || []).every(
                ({ name }) => !getInjectionNameError(name)
              )
          ),
        },
      },
    }
  },
}
</script>
