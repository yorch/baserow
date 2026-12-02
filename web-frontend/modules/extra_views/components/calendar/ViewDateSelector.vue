<template>
  <div class="view-date-selector">
    <a class="view-date-selector__button" @click="$emit('previous')">
      <i class="iconoir-nav-arrow-left"></i>
    </a>
    <ViewDateIndicator :date="date" :format="format" />
    <a class="view-date-selector__button" @click="$emit('next')">
      <i class="iconoir-nav-arrow-right"></i>
    </a>
    <a
      class="view-date-selector__today"
      :class="{ 'view-date-selector__today--disabled': isToday }"
      @click="$emit('today')"
    >
      {{ $t('calendarView.today') }}
    </a>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import moment from '@baserow/modules/core/moment'
import ViewDateIndicator from '@baserow/modules/extra_views/components/calendar/ViewDateIndicator'

const props = defineProps({
  date: { type: String, required: true },
  format: { type: String, required: false, default: 'MMMM YYYY' },
})
defineEmits(['previous', 'next', 'today'])

const isToday = computed(() =>
  moment.utc(props.date).isSame(moment.utc(), 'month')
)
</script>
