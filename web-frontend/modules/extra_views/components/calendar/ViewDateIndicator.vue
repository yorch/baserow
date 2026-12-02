<template>
  <div class="view-date-indicator">{{ label }}</div>
</template>

<script setup>
import { computed } from 'vue'
import moment from '@baserow/modules/core/moment'

const props = defineProps({
  date: { type: String, required: true },
  format: { type: String, required: false, default: 'MMMM YYYY' },
})

const label = computed(() => moment.utc(props.date).format(props.format))
</script>
