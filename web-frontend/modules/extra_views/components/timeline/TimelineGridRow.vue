<template>
  <div
    class="timeline-grid-row"
    :style="{ top: top + 'px', height: height + 'px' }"
  >
    <template v-if="geometry">
      <div
        class="timeline-grid-row__bar"
        :class="{
          'timeline-grid-row__bar--dragging': dragMode !== null,
          'timeline-grid-row__bar--starts-before': geometry.startsBefore,
          'timeline-grid-row__bar--ends-after': geometry.endsAfter,
        }"
        :style="{
          left: currentLeft + 'px',
          width: currentWidth + 'px',
        }"
        @mousedown.left="down($event, 'move')"
      >
        <span
          v-if="!readOnly"
          class="timeline-grid-row__handle timeline-grid-row__handle--start"
          @mousedown.left.stop="down($event, 'start')"
        ></span>
        <span class="timeline-grid-row__label">{{ label }}</span>
        <span class="timeline-grid-row__duration">{{ durationLabel }}</span>
        <span
          v-if="!readOnly"
          class="timeline-grid-row__handle timeline-grid-row__handle--end"
          @mousedown.left.stop="down($event, 'end')"
        ></span>
      </div>
    </template>
    <div v-else class="timeline-grid-row__empty"></div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { useNuxtApp } from '#imports'
import moment from '@baserow/modules/core/moment'
import {
  TIMESCALE_SETTINGS,
  getBarGeometry,
  pixelsToSteps,
} from '@baserow/modules/extra_views/utils/timeline'

const DRAG_THRESHOLD = 3

const props = defineProps({
  row: { type: Object, required: true },
  top: { type: Number, required: true },
  height: { type: Number, required: true },
  label: { type: String, required: false, default: '' },
  startField: { type: Object, required: true },
  endField: { type: Object, required: true },
  range: { type: Object, required: true },
  width: { type: Number, required: true },
  timescale: { type: String, required: true },
  readOnly: { type: Boolean, required: false, default: false },
})
const emit = defineEmits(['change', 'open'])

const { $i18n } = useNuxtApp()

const includeTime = computed(() => !!props.startField.date_include_time)
const startValue = computed(() => props.row[`field_${props.startField.id}`])
const endValue = computed(() => props.row[`field_${props.endField.id}`])
const geometry = computed(() =>
  getBarGeometry(
    startValue.value,
    endValue.value,
    props.range,
    props.width,
    includeTime.value
  )
)

// Drag state: pixels the pointer moved since the mousedown.
const dragMode = ref(null)
const dragStartX = ref(0)
const delta = ref(0)
const moved = ref(false)

const currentLeft = computed(() => {
  const base = geometry.value.left
  return dragMode.value === 'move' || dragMode.value === 'start'
    ? base + delta.value
    : base
})
const currentWidth = computed(() => {
  const base = geometry.value.width
  if (dragMode.value === 'start') {
    return Math.max(base - delta.value, 6)
  }
  if (dragMode.value === 'end') {
    return Math.max(base + delta.value, 6)
  }
  return base
})

const durationLabel = computed(() => {
  if (!startValue.value || !endValue.value) {
    return ''
  }
  const days =
    Math.abs(
      moment.utc(endValue.value).diff(moment.utc(startValue.value), 'days')
    ) + (includeTime.value ? 0 : 1)
  return $i18n.t('timelineGridRow.days', { count: days }, days)
})

const onMove = (event) => {
  delta.value = event.clientX - dragStartX.value
  if (Math.abs(delta.value) > DRAG_THRESHOLD) {
    moved.value = true
  }
}

const finish = () => {
  document.removeEventListener('mousemove', onMove)
  document.removeEventListener('mouseup', finish)
  const mode = dragMode.value
  dragMode.value = null
  if (!moved.value) {
    emit('open', props.row)
    delta.value = 0
    return
  }
  const step = TIMESCALE_SETTINGS[props.timescale].step
  const steps = pixelsToSteps(delta.value, props.range, props.width, step)
  delta.value = 0
  if (steps !== 0 && mode) {
    emit('change', { row: props.row, mode, steps, unit: step })
  }
}

const down = (event, mode) => {
  if (props.readOnly) {
    emit('open', props.row)
    return
  }
  dragMode.value = mode
  dragStartX.value = event.clientX
  delta.value = 0
  moved.value = false
  document.addEventListener('mousemove', onMove)
  document.addEventListener('mouseup', finish)
}

onBeforeUnmount(() => {
  document.removeEventListener('mousemove', onMove)
  document.removeEventListener('mouseup', finish)
})
</script>
