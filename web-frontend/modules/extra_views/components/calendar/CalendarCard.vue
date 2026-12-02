<template>
  <RowCard
    class="calendar-card"
    :fields="fields"
    :row="row"
    :workspace-id="workspaceId"
    :cover-image-field="null"
    :decorations-by-place="decorationsByPlace"
    :class="{ 'calendar-card--dimmed': !row._.matchSearch }"
    @mousedown="$emit('mousedown', $event)"
  />
</template>

<script setup>
import RowCard from '@baserow/modules/database/components/card/RowCard'

defineProps({
  row: { type: Object, required: true },
  fields: { type: Array, required: true },
  workspaceId: { type: Number, required: true },
  decorationsByPlace: { type: Object, required: false, default: () => ({}) },
})
defineEmits(['mousedown'])
</script>
