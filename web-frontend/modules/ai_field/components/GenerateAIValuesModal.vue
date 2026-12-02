<template>
  <Modal ref="modal" :small="true">
    <h2 class="box__title">{{ $t('generateAIValuesModal.title') }}</h2>
    <p class="generate-ai-values-modal__description">
      {{ $t('generateAIValuesModal.description', { name: field.name }) }}
    </p>
    <div v-if="field.error" class="alert alert--simple alert--error">
      <div class="alert__content">{{ field.error }}</div>
    </div>
    <form @submit.prevent="submit">
      <FormGroup
        small-label
        :label="$t('generateAIValuesModal.scopeLabel')"
        class="margin-bottom-2"
      >
        <RadioGroup
          v-model="scope"
          :options="scopeOptions"
          vertical-layout
        ></RadioGroup>
      </FormGroup>
      <div class="control margin-bottom-2">
        <div class="control__elements">
          <Checkbox v-model="onlyEmpty">{{
            $t('generateAIValuesModal.onlyEmpty')
          }}</Checkbox>
        </div>
      </div>
      <div class="actions actions--right">
        <Button
          type="primary"
          :loading="running"
          :disabled="running || !!field.error"
        >
          {{ $t('generateAIValuesModal.generate') }}
        </Button>
      </div>
    </form>
  </Modal>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useGenerateAIValues } from '@baserow/modules/ai_field/composables/useGenerateAIValues'

const props = defineProps({
  field: { type: Object, required: true },
  view: { type: Object, required: false, default: null },
})

const { t } = useI18n()
const modal = ref(null)
const scope = ref(props.view ? 'view' : 'table')
const onlyEmpty = ref(false)

const { running, generateForView } = useGenerateAIValues(() => props.field)

const scopeOptions = computed(() => {
  const options = []
  if (props.view) {
    options.push({
      value: 'view',
      label: t('generateAIValuesModal.scopeView', { name: props.view.name }),
    })
  }
  options.push({
    value: 'table',
    label: t('generateAIValuesModal.scopeTable'),
  })
  return options
})

async function submit() {
  const job = await generateForView({
    viewId: scope.value === 'view' && props.view ? props.view.id : null,
    onlyEmpty: onlyEmpty.value,
  })
  if (job) {
    modal.value?.hide()
  }
}

defineExpose({
  show: (...args) => modal.value?.show(...args),
  hide: (...args) => modal.value?.hide(...args),
})
</script>
