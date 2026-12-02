<template>
  <div
    v-if="value"
    class="left-border-decorator"
    :class="`background-color--${value}`"
  ></div>
</template>

<script setup>
defineProps({
  // The name of the color, empty if the row must not be colored.
  value: { type: String, required: false, default: '' },
})
</script>
