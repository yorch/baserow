<template>
  <div
    class="calendar-month-day"
    :class="{
      'calendar-month-day--outside': !inMonth,
      'calendar-month-day--today': isToday,
    }"
  >
    <div class="calendar-month-day__header">
      <span class="calendar-month-day__number">{{ number }}</span>
      <a
        v-if="canCreateRow"
        class="calendar-month-day__create"
        @click="$emit('create-row', day)"
      >
        <i class="iconoir-plus"></i>
      </a>
    </div>
    <div class="calendar-month-day__cards">
      <CalendarCard
        v-for="row in visibleRows"
        :key="'card-' + row.id"
        :row="row"
        :fields="fields"
        :workspace-id="workspaceId"
        :decorations-by-place="decorationsByPlace"
        @mousedown="$emit('open-row', row)"
      />
    </div>
    <a
      v-if="hiddenRowsCount > 0"
      ref="moreLink"
      class="calendar-month-day__more"
      @click="expanded.toggle(moreLink, 'bottom', 'left', 4)"
    >
      {{
        $t(
          'calendarMonthDay.hiddenRowsCount',
          { hiddenRowsCount },
          hiddenRowsCount
        )
      }}
    </a>
    <CalendarMonthDayExpanded
      ref="expanded"
      :day="day"
      :stack="stack"
      :fields="fields"
      :workspace-id="workspaceId"
      :decorations-by-place="decorationsByPlace"
      @open-row="$emit('open-row', $event)"
      @fetch-more="$emit('fetch-more', day)"
    />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import moment from '@baserow/modules/core/moment'
import CalendarCard from '@baserow/modules/extra_views/components/calendar/CalendarCard'
import CalendarMonthDayExpanded from '@baserow/modules/extra_views/components/calendar/CalendarMonthDayExpanded'

const MAX_VISIBLE_CARDS = 3

const props = defineProps({
  day: { type: String, required: true },
  month: { type: Number, required: true },
  stack: {
    type: Object,
    required: false,
    default: () => ({ count: 0, results: [] }),
  },
  fields: { type: Array, required: true },
  workspaceId: { type: Number, required: true },
  decorationsByPlace: { type: Object, required: false, default: () => ({}) },
  canCreateRow: { type: Boolean, required: false, default: false },
})
defineEmits(['open-row', 'create-row', 'fetch-more'])

const expanded = ref(null)
const moreLink = ref(null)

const date = computed(() => moment.utc(props.day))
const number = computed(() => date.value.date())
const inMonth = computed(() => date.value.month() === props.month)
const isToday = computed(() => date.value.isSame(moment.utc(), 'day'))
const visibleRows = computed(() =>
  props.stack.results.slice(0, MAX_VISIBLE_CARDS)
)
const hiddenRowsCount = computed(() =>
  Math.max(props.stack.count - MAX_VISIBLE_CARDS, 0)
)
</script>
