<template>
  <Context ref="context" class="kanban-view-stack-context">
    <ul class="context__menu">
      <li v-if="canCreateRow" class="context__menu-item">
        <a class="context__menu-item-link" @click="emitAndHide('create-row')">
          <i class="context__menu-item-icon iconoir-plus"></i>
          {{ $t('kanbanViewStackContext.createCard') }}
        </a>
      </li>
      <li v-if="option && canEditStack" class="context__menu-item">
        <a class="context__menu-item-link" @click="emitAndHide('edit')">
          <i class="context__menu-item-icon iconoir-edit-pencil"></i>
          {{ $t('kanbanViewStackContext.editStack') }}
        </a>
      </li>
      <li v-if="option && canEditStack" class="context__menu-item">
        <a
          class="context__menu-item-link context__menu-item-link--delete"
          @click="emitAndHide('delete')"
        >
          <i class="context__menu-item-icon iconoir-bin"></i>
          {{ $t('kanbanViewStackContext.deleteStack') }}
        </a>
      </li>
    </ul>
  </Context>
</template>

<script setup>
import { ref } from 'vue'

defineProps({
  option: { type: Object, required: false, default: null },
  stackId: { type: String, required: true },
  canCreateRow: { type: Boolean, required: false, default: false },
  canEditStack: { type: Boolean, required: false, default: true },
})
const emit = defineEmits(['create-row', 'edit', 'delete'])

const context = ref(null)

const toggle = (...args) => context.value.toggle(...args)
const hide = () => context.value.hide()
const emitAndHide = (name) => {
  emit(name)
  hide()
}
defineExpose({ toggle, hide })
</script>
