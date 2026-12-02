<template>
  <Context ref="context" class="timeline-timescale-context">
    <ul class="context__menu">
      <li
        v-for="timescale in TIMESCALES"
        :key="timescale"
        class="context__menu-item"
      >
        <a
          class="context__menu-item-link"
          :class="{ active: timescale === value }"
          @click="select(timescale)"
        >
          {{ $t('timelineTimescaleContext.' + timescale) }}
        </a>
      </li>
    </ul>
  </Context>
</template>

<script setup>
import { ref } from 'vue'
import { TIMESCALES } from '@baserow/modules/extra_views/utils/timeline'

defineProps({
  value: { type: String, required: true },
})
const emit = defineEmits(['select'])

const context = ref(null)

const select = (timescale) => {
  emit('select', timescale)
  context.value.hide()
}
defineExpose({ toggle: (...args) => context.value.toggle(...args) })
</script>
