<template>
  <Modal ref="modal" :small="true">
    <h2 class="box__title">{{ $t('aiFormulaModal.title') }}</h2>
    <Alert v-if="error" type="error">
      <p>{{ error }}</p>
    </Alert>
    <form @submit.prevent="generate">
      <SelectAIModelForm
        ref="modelForm"
        :database="database"
        feature-type="ai_fields"
      />
      <FormGroup
        small-label
        required
        :label="$t('aiFormulaModal.promptLabel')"
        :helper-text="$t('aiFormulaModal.promptHelper')"
        :error="promptTouched && !promptValid"
        class="margin-bottom-2"
      >
        <FormTextarea
          v-model="prompt"
          :rows="4"
          :maxlength="maxPromptLength"
          :placeholder="$t('aiFormulaModal.promptPlaceholder')"
          @blur="promptTouched = true"
        />
        <template #error>{{ $t('error.requiredField') }}</template>
      </FormGroup>
      <div class="actions actions--right">
        <Button type="primary" :loading="loading" :disabled="loading">
          {{ $t('aiFormulaModal.generate') }}
        </Button>
      </div>
    </form>
  </Modal>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#app'
import SelectAIModelForm from '@baserow/modules/core/components/ai/SelectAIModelForm'
import AIFieldService from '@baserow/modules/ai_field/services/aiField'
import { aiProviderErrorMessage } from '@baserow/modules/core/utils/aiProvider'

// Mirrors the limit of the endpoint.
const MAX_PROMPT_LENGTH = 1000

const props = defineProps({
  database: { type: Object, required: true },
  table: { type: Object, required: true },
})
const emit = defineEmits(['update-formula'])

const { $client, $i18n } = useNuxtApp()

const modal = ref(null)
const modelForm = ref(null)
const prompt = ref('')
const promptTouched = ref(false)
const loading = ref(false)
const error = ref('')

const maxPromptLength = MAX_PROMPT_LENGTH
const promptValid = computed(() => prompt.value.trim().length > 0)

async function generate() {
  promptTouched.value = true
  modelForm.value?.touch()
  if (!promptValid.value || !modelForm.value?.isFormValid()) {
    return
  }
  const values = modelForm.value.getFormValues()
  loading.value = true
  error.value = ''
  try {
    const { data } = await AIFieldService($client).generateFormula(
      props.table.id,
      {
        aiType: values.ai_generative_ai_type,
        aiModel: values.ai_generative_ai_model,
        aiTemperature: values.ai_temperature,
        aiPrompt: prompt.value.trim(),
      }
    )
    emit('update-formula', data.formula)
    modal.value?.hide()
  } catch (e) {
    error.value = aiProviderErrorMessage(
      e,
      $i18n.t('aiFormulaModal.generationFailed')
    )
  } finally {
    loading.value = false
  }
}

defineExpose({
  show: (...args) => modal.value?.show(...args),
  hide: (...args) => modal.value?.hide(...args),
})
</script>
