<template>
  <div class="restricted-view-filter-context">
    {{ $t('restrictedViewFilterContext.filtersEnforced') }}
  </div>
</template>

<script setup>
defineProps({
  view: { type: Object, required: true },
  fields: { type: Array, required: false, default: () => [] },
  database: { type: Object, required: true },
  readOnly: { type: Boolean, required: false, default: false },
})
</script>
