<template>
  <li class="context__menu-item">
    <ManageMembersItem
      :workspace="workspace"
      scope-type="database_view"
      :scope="view"
      :parents="[database.name, table.name]"
    />
  </li>
</template>

<script setup>
import ManageMembersItem from '@baserow/modules/rbac/components/context/ManageMembersItem'

defineProps({
  workspace: { type: Object, required: true },
  database: { type: Object, required: true },
  table: { type: Object, required: true },
  view: { type: Object, required: true },
})
</script>
