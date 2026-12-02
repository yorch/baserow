<template>
  <Modal ref="modal" @hidden="reset">
    <h2 class="box__title">
      {{
        option
          ? $t('kanbanViewStackContext.editStack')
          : $t('kanbanView.addStack')
      }}
    </h2>
    <form @submit.prevent="submit">
      <FormGroup :label="$t('kanbanViewOptionForm.selectOption')" required>
        <div class="kanban-view-option-form">
          <a
            ref="colorLink"
            class="kanban-view-option-form__color"
            :class="'background-color--' + color"
            @click="colorContext.toggle(colorLink, 'bottom', 'left', 4)"
          ></a>
          <FormInput v-model="value" :disabled="loading" />
        </div>
        <ColorSelectContext
          ref="colorContext"
          :active="color"
          @selected="color = $event"
        />
      </FormGroup>
      <div class="actions">
        <div class="align-right">
          <Button
            type="primary"
            size="large"
            :loading="loading"
            :disabled="loading || !value.trim()"
          >
            {{ $t('selectDateFieldModal.save') }}
          </Button>
        </div>
      </div>
    </form>
  </Modal>
</template>

<script setup>
import { ref, watch } from 'vue'
import { randomColor } from '@baserow/modules/core/utils/colors'
import ColorSelectContext from '@baserow/modules/core/components/ColorSelectContext'

const props = defineProps({
  option: { type: Object, required: false, default: null },
  loading: { type: Boolean, required: false, default: false },
})
const emit = defineEmits(['submit'])

const modal = ref(null)
const colorLink = ref(null)
const colorContext = ref(null)
const value = ref('')
const color = ref(randomColor())

const reset = () => {
  value.value = props.option ? props.option.value : ''
  color.value = props.option ? props.option.color : randomColor()
}
watch(() => props.option, reset, { immediate: true })

const submit = () => {
  emit('submit', { value: value.value.trim(), color: color.value })
}
const show = () => {
  reset()
  modal.value.show()
}
const hide = () => modal.value.hide()
defineExpose({ show, hide })
</script>
