<template>
  <Badge class="team-role-field" size="small">
    <i v-if="role?.icon" :class="role.icon" aria-hidden="true"></i>
    {{ role?.name || row.default_role }}
  </Badge>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  row: { type: Object, required: true },
  column: { type: Object, required: true },
})

const role = computed(() =>
  props.column.additionalProps.roles.find(
    ({ uid }) => uid === props.row.default_role
  )
)
</script>
