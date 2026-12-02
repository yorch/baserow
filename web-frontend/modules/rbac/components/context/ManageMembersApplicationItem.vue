<template>
  <ManageMembersItem
    :workspace="application.workspace"
    scope-type="application"
    :scope="application"
  />
</template>

<script setup>
import ManageMembersItem from '@baserow/modules/rbac/components/context/ManageMembersItem'

defineProps({
  application: { type: Object, required: true },
})
</script>
