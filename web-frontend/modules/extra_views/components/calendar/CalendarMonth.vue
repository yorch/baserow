<template>
  <div class="calendar-month">
    <div class="calendar-month__weekdays">
      <div
        v-for="weekday in weekdays"
        :key="weekday"
        class="calendar-month__weekday"
      >
        {{ weekday }}
      </div>
    </div>
    <div class="calendar-month__grid">
      <CalendarMonthDay
        v-for="day in days"
        :key="day"
        :day="day"
        :month="month"
        :stack="dateStacks[day] || undefined"
        :fields="fields"
        :workspace-id="workspaceId"
        :decorations-by-place="decorationsByPlace"
        :can-create-row="canCreateRow"
        @open-row="$emit('open-row', $event)"
        @create-row="$emit('create-row', $event)"
        @fetch-more="$emit('fetch-more', $event)"
      />
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import moment from '@baserow/modules/core/moment'
import {
  DAY_FORMAT,
  getFirstDayOfWeek,
  getMonthGridDays,
} from '@baserow/modules/extra_views/utils/calendar'
import CalendarMonthDay from '@baserow/modules/extra_views/components/calendar/CalendarMonthDay'

const props = defineProps({
  selectedDate: { type: String, required: true },
  dateStacks: { type: Object, required: true },
  fields: { type: Array, required: true },
  workspaceId: { type: Number, required: true },
  decorationsByPlace: { type: Object, required: false, default: () => ({}) },
  canCreateRow: { type: Boolean, required: false, default: false },
})
defineEmits(['open-row', 'create-row', 'fetch-more'])

const month = computed(() => moment.utc(props.selectedDate).month())
const days = computed(() =>
  getMonthGridDays(props.selectedDate).map((d) => d.format(DAY_FORMAT))
)
const weekdays = computed(() => {
  const first = getFirstDayOfWeek()
  const names = moment.weekdaysShort()
  return Array.from({ length: 7 }, (_, i) => names[(first + i) % 7])
})
</script>
