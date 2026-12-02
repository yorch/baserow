<template>
  <span class="highest-role-field">
    <i
      v-if="role"
      class="highest-role-field__icon"
      :class="role.getIconClass()"
      aria-hidden="true"
    ></i>
    <span v-if="role">{{ role.getName() }}</span>
  </span>
</template>

<script setup>
import { computed } from 'vue'
import { useNuxtApp } from '#imports'

const props = defineProps({
  row: { type: Object, required: true },
  column: { type: Object, required: true },
})

const { $registry } = useNuxtApp()

// The backend sends `MEMBER` for the builders that were stored that way.
const role = computed(() => {
  const uid =
    props.row.highest_role_uid === 'MEMBER'
      ? 'BUILDER'
      : props.row.highest_role_uid
  if (!uid) {
    return null
  }
  return (
    Object.values($registry.getAll('roles')).find(
      (type) => type.getUid() === uid
    ) || null
  )
})
</script>
