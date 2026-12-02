<template>
  <TeamsTable :workspace="workspace" />
</template>

<script setup>
import TeamsTable from '@baserow/modules/rbac/components/teams/TeamsTable'

defineProps({
  workspace: { type: Object, required: true },
})
</script>
