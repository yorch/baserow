<template>
  <a
    v-if="isVisible"
    class="context__menu-item-link"
    @click="changeOwnershipType"
  >
    <i class="context__menu-item-icon" :class="iconClass"></i>
    {{ label }}
  </a>
</template>

<script setup>
import { computed } from 'vue'
import { notifyIf } from '@baserow/modules/core/utils/error'

const OWNERSHIP_TYPE_COLLABORATIVE = 'collaborative'
const OWNERSHIP_TYPE_PERSONAL = 'personal'

const props = defineProps({
  view: { type: Object, required: true },
  database: { type: Object, required: true },
})

const { $store, $hasPermission, $i18n } = useNuxtApp()

const isPersonal = computed(
  () => props.view.ownership_type === OWNERSHIP_TYPE_PERSONAL
)

// Only the views that are shared with everybody, or that are personal, can be
// switched. The other ownership types, like restricted ones, can't.
const isSwitchable = computed(() =>
  [OWNERSHIP_TYPE_COLLABORATIVE, OWNERSHIP_TYPE_PERSONAL].includes(
    props.view.ownership_type
  )
)

const targetOwnershipType = computed(() =>
  isPersonal.value ? OWNERSHIP_TYPE_COLLABORATIVE : OWNERSHIP_TYPE_PERSONAL
)

const label = computed(() =>
  $i18n.t(
    isPersonal.value ? 'viewContext.toCollaborative' : 'viewContext.toPersonal'
  )
)

const iconClass = computed(() =>
  isPersonal.value ? 'baserow-icon-team' : 'iconoir-user'
)

const isVisible = computed(() => {
  if (!isSwitchable.value) {
    return false
  }

  // A personal view that becomes collaborative is checked as the collaborative view
  // it will be, so only the permission to change that kind of view counts.
  const context = isPersonal.value
    ? {
        ...props.view,
        ownership_type: targetOwnershipType.value,
        owned_by_id: null,
      }
    : props.view

  return $hasPermission(
    'database.table.view.update',
    context,
    props.database.workspace.id
  )
})

async function changeOwnershipType() {
  try {
    await $store.dispatch('view/update', {
      view: props.view,
      values: { ownership_type: targetOwnershipType.value },
    })
  } catch (error) {
    notifyIf(error, 'view')
  }
}
</script>
