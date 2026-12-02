<template>
  <form @submit.prevent @keydown.enter.prevent>
    <Alert type="warning" class="margin-bottom-2">
      <template #title>{{ $t('iframeElementForm.warningTitle') }}</template>
      <p>{{ $t('htmlElementForm.warningMessage') }}</p>
    </Alert>
    <FormGroup
      :label="$t('htmlElement.source')"
      small-label
      required
      class="margin-bottom-2"
    >
      <InjectedFormulaInput
        v-model="v$.values.html.$model"
        :placeholder="$t('htmlElement.sourcePlaceholder')"
        textarea
      />
      <template #helper>{{ $t('htmlElement.sourceHelp') }}</template>
    </FormGroup>
  </form>
</template>

<script>
import { useVuelidate } from '@vuelidate/core'
import elementForm from '@baserow/modules/builder/mixins/elementForm'
import InjectedFormulaInput from '@baserow/modules/core/components/formula/InjectedFormulaInput.vue'

export default {
  name: 'HTMLElementForm',
  components: { InjectedFormulaInput },
  mixins: [elementForm],
  setup() {
    return { v$: useVuelidate() }
  },
  data() {
    return {
      allowedValues: ['html'],
      values: {
        html: {},
      },
    }
  },
  validations() {
    return {
      values: {
        html: {},
      },
    }
  },
}
</script>
