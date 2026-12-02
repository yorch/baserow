<template>
  <Context ref="context">
    <ul class="context__menu">
      <li class="context__menu-item">
        <a
          class="context__menu-item-link"
          :class="{ disabled: !canUpdate }"
          @click="canUpdate && choose('edit')"
        >
          <i class="context__menu-item-icon iconoir-edit-pencil"></i>
          {{ $t('rowCommentContext.edit') }}
        </a>
      </li>
      <li class="context__menu-item">
        <a
          class="context__menu-item-link context__menu-item-link--delete"
          :class="{ disabled: !canDelete }"
          @click="canDelete && choose('delete')"
        >
          <i class="context__menu-item-icon iconoir-bin"></i>
          {{ $t('rowCommentContext.delete') }}
        </a>
      </li>
    </ul>
  </Context>
</template>

<script setup>
import { ref } from 'vue'

defineProps({
  canUpdate: { type: Boolean, default: true },
  canDelete: { type: Boolean, default: true },
})
const emit = defineEmits(['edit', 'delete'])

const context = ref(null)

const choose = (action) => {
  context.value.hide()
  emit(action)
}

defineExpose({
  toggle: (...args) => context.value.toggle(...args),
  hide: () => context.value.hide(),
})
</script>
