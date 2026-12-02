<template>
  <div>
    <a class="context__menu-item-link" @click="open">
      <i class="context__menu-item-icon iconoir-community"></i>
      {{ $t('manageMembersContextItem.label') }}
    </a>
    <InviteModal ref="modal" :workspace="workspace" :target="target" />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import InviteModal from '@baserow/modules/core/components/invitation/InviteModal'

const props = defineProps({
  workspace: { type: Object, required: true },
  scopeType: { type: String, required: true },
  scope: { type: Object, required: true },
  // The names of what the scope lives in, from the outermost to the innermost.
  parents: { type: Array, default: () => [] },
})

const modal = ref(null)

const target = computed(() => ({
  type: 'scope',
  scopeType: props.scopeType,
  scope: props.scope,
  parents: props.parents,
}))

function open() {
  modal.value.show()
}
</script>
