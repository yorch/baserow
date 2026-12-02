<template>
  <div :class="value ? `background-color--${value}` : ''">
    <slot></slot>
  </div>
</template>

<script setup>
defineProps({
  // The name of the color, empty if the row must not be colored.
  value: { type: String, required: false, default: '' },
})
</script>
