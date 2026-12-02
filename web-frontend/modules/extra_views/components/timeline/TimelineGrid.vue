<template>
  <div ref="scroll" class="timeline-grid" @scroll="onScroll">
    <div class="timeline-grid__header">
      <div class="timeline-grid__corner"></div>
      <div class="timeline-grid__columns">
        <div
          v-for="column in columns"
          :key="column.key"
          class="timeline-grid__column"
          :class="{ 'timeline-grid__column--today': column.today }"
          :style="{ left: column.left + 'px', width: column.width + 'px' }"
        >
          {{ column.label }}
        </div>
      </div>
    </div>
    <div class="timeline-grid__body" :style="{ height: bodyHeight + 'px' }">
      <div class="timeline-grid__labels">
        <div
          v-for="entry in entries"
          :key="'label-' + entry.item.id"
          class="timeline-grid__label"
          :style="{ top: entry.position.top + 'px', height: rowHeight + 'px' }"
          @click="$emit('open-row', entry.item)"
        >
          {{ getLabel(entry.item) }}
        </div>
      </div>
      <div
        ref="plot"
        class="timeline-grid__plot"
        :style="{ width: width + 'px' }"
      >
        <div
          v-for="column in columns"
          :key="'line-' + column.key"
          class="timeline-grid__line"
          :style="{ left: column.left + 'px' }"
        ></div>
        <TimelineGridRow
          v-for="entry in entries"
          :key="'row-' + entry.item.id"
          :row="entry.item"
          :top="entry.position.top"
          :height="rowHeight"
          :label="getLabel(entry.item)"
          :start-field="startField"
          :end-field="endField"
          :range="range"
          :width="width"
          :timescale="timescale"
          :read-only="readOnly"
          @change="$emit('change', $event)"
          @open="$emit('open-row', $event)"
        />
        <TimelineGridRowFieldRules
          :rows="entries"
          :fields="fields"
          :view="view"
          :database="database"
          :width="width"
          :height="bodyHeight"
          :store-prefix="storePrefix"
        />
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, provide, ref } from 'vue'
import moment from '@baserow/modules/core/moment'
import {
  TIMESCALE_SETTINGS,
  getBarGeometry,
} from '@baserow/modules/extra_views/utils/timeline'
import TimelineGridRow from '@baserow/modules/extra_views/components/timeline/TimelineGridRow'
import TimelineGridRowFieldRules from '@baserow/modules/extra_views/components/timeline/TimelineGridRowFieldRules'

const ROW_HEIGHT = 33
const LEFT_PADDING = 2
const MIN_PLOT_WIDTH = 480

const props = defineProps({
  rows: { type: Array, required: true },
  fields: { type: Array, required: true },
  view: { type: Object, required: true },
  database: { type: Object, required: true },
  startField: { type: Object, required: true },
  endField: { type: Object, required: true },
  range: { type: Object, required: true },
  timescale: { type: String, required: true },
  readOnly: { type: Boolean, required: false, default: false },
  storePrefix: { type: String, required: false, default: '' },
})
const emit = defineEmits(['change', 'open-row', 'fetch-more'])

const rowHeight = ROW_HEIGHT
const scroll = ref(null)
const width = ref(MIN_PLOT_WIDTH)
let observer = null

const entries = computed(() =>
  props.rows.map((item, index) => ({
    item,
    position: { top: index * rowHeight },
  }))
)
const bodyHeight = computed(() => entries.value.length * rowHeight)
const primaryField = computed(() => props.fields.find((f) => f.primary))

const columns = computed(() => {
  const settings = TIMESCALE_SETTINGS[props.timescale]
  const total = props.range.end.diff(props.range.start)
  const result = []
  const cursor = props.range.start.clone()
  const today = moment.utc()
  while (cursor.isBefore(props.range.end)) {
    const next = cursor.clone().add(1, settings.unit)
    result.push({
      key: cursor.toISOString(),
      label: cursor.format(settings.format),
      left: (cursor.diff(props.range.start) / total) * width.value,
      width: (next.diff(cursor) / total) * width.value,
      today: today.isSame(cursor, settings.unit),
    })
    cursor.add(1, settings.unit)
  }
  return result
})

const getLabel = (row) => {
  const field = primaryField.value
  const value = field ? row[`field_${field.id}`] : null
  return value === null || value === undefined ? '' : `${value}`
}

/**
 * Overlays use this to find the pixel position of the bar of a buffer item (an item
 * of the `rows` prop they receive), relative to the plot.
 */
const getRowPosition = (entry) => {
  const geometry = getBarGeometry(
    entry.item[`field_${props.startField.id}`],
    entry.item[`field_${props.endField.id}`],
    props.range,
    width.value,
    !!props.startField.date_include_time
  )
  if (!geometry) {
    return null
  }
  return {
    left: LEFT_PADDING + geometry.left,
    top: entry.position.top,
    width: geometry.width,
    height: rowHeight,
  }
}
provide('getRowPosition', getRowPosition)

const onScroll = (event) => {
  const el = event.target
  if (el.scrollTop + el.clientHeight >= el.scrollHeight - 100) {
    emit('fetch-more')
  }
}

const measure = () => {
  if (scroll.value) {
    width.value = Math.max(scroll.value.clientWidth - 200, MIN_PLOT_WIDTH)
  }
}
onMounted(() => {
  measure()
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(measure)
    observer.observe(scroll.value)
  }
})
onBeforeUnmount(() => observer && observer.disconnect())
</script>
