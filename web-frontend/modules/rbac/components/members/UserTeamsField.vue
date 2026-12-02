<template>
  <ExpandOnOverflowList :row="row" :column="column" class="user-teams-field">
    <template #no-records>
      <span class="user-teams-field__empty">
        {{ $t('userTeamsField.no_records') }}
      </span>
    </template>
  </ExpandOnOverflowList>
</template>

<script setup>
import ExpandOnOverflowList from '@baserow/modules/core/components/crudTable/ExpandOnOverflowList'

defineProps({
  row: { type: Object, required: true },
  column: { type: Object, required: true },
})
</script>
