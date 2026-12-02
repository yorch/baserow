<template>
  <ManageMembersItem
    :workspace="database.workspace"
    scope-type="database_table"
    :scope="table"
    :parents="[database.name]"
  />
</template>

<script setup>
import ManageMembersItem from '@baserow/modules/rbac/components/context/ManageMembersItem'

defineProps({
  table: { type: Object, required: true },
  database: { type: Object, required: true },
})
</script>
