<template>
  <Context ref="context" class="calendar-month-day-expanded">
    <div class="calendar-month-day-expanded__title">{{ title }}</div>
    <div class="calendar-month-day-expanded__cards" @scroll="onScroll">
      <CalendarCard
        v-for="row in stack.results"
        :key="'expanded-' + row.id"
        :row="row"
        :fields="fields"
        :workspace-id="workspaceId"
        :decorations-by-place="decorationsByPlace"
        @mousedown="$emit('open-row', row)"
      />
      <div v-if="stack.loading" class="loading-spinner"></div>
      <a
        v-else-if="loadFailed"
        class="calendar-month-day-expanded__retry"
        @click="$emit('fetch-more')"
      >
        {{ $t('calendarMonthDayExpanded.tryAgain') }}
      </a>
    </div>
  </Context>
</template>

<script setup>
import { computed, ref } from 'vue'
import moment from '@baserow/modules/core/moment'
import CalendarCard from '@baserow/modules/extra_views/components/calendar/CalendarCard'

const props = defineProps({
  day: { type: String, required: true },
  stack: { type: Object, required: true },
  fields: { type: Array, required: true },
  workspaceId: { type: Number, required: true },
  decorationsByPlace: { type: Object, required: false, default: () => ({}) },
})
const emit = defineEmits(['open-row', 'fetch-more'])

const context = ref(null)
const title = computed(() => moment.utc(props.day).format('dddd, LL'))
const loadFailed = computed(
  () => !props.stack.loading && props.stack.results.length < props.stack.count
)

const onScroll = (event) => {
  const el = event.target
  if (el.scrollTop + el.clientHeight >= el.scrollHeight - 50) {
    emit('fetch-more')
  }
}
defineExpose({
  toggle: (...args) => context.value.toggle(...args),
  show: (...args) => context.value.show(...args),
  hide: () => context.value.hide(),
})
</script>
