<template>
  <form class="automatic-snapshot-schedule-form" @submit.prevent="submit">
    <FormGroup :label="$t('automaticSnapshots.repeatLabel')" required>
      <Dropdown v-model="values.interval" :disabled="loading">
        <DropdownItem
          v-for="interval in intervals"
          :key="interval"
          :name="$t(`automaticSnapshots.repeat${interval}`)"
          :value="interval"
        />
      </Dropdown>
    </FormGroup>

    <FormGroup
      v-if="values.interval === 'MINUTE'"
      :label="$t('automaticSnapshots.everyMinutesLabel')"
      :error="errors.everyMinutes"
      required
      class="margin-top-2"
    >
      <FormInput v-model="values.everyMinutes" type="number" />
      <template #error>
        {{
          $t('automaticSnapshots.everyMinutesError', {
            min: minimumMinutes,
          })
        }}
      </template>
    </FormGroup>

    <FormGroup
      v-if="values.interval === 'HOUR'"
      :label="$t('automaticSnapshots.minutePastLabel')"
      :error="errors.minutePast"
      required
      class="margin-top-2"
    >
      <FormInput v-model="values.minutePast" type="number" />
      <template #error>{{ $t('automaticSnapshots.minutePastError') }}</template>
    </FormGroup>

    <FormGroup
      v-if="values.interval === 'WEEK'"
      :label="$t('automaticSnapshots.weekdayLabel')"
      required
      class="margin-top-2"
    >
      <Dropdown v-model="values.dayOfWeek" :disabled="loading">
        <DropdownItem
          v-for="(day, index) in weekdays"
          :key="day"
          :name="$t(`automaticSnapshots.${day}`)"
          :value="index"
        />
      </Dropdown>
    </FormGroup>

    <FormGroup
      v-if="values.interval === 'MONTH'"
      :label="$t('automaticSnapshots.dayOfMonthLabel')"
      required
      class="margin-top-2"
    >
      <Dropdown v-model="values.dayOfMonth" :disabled="loading">
        <DropdownItem
          v-for="day in 31"
          :key="day"
          :name="String(day)"
          :value="day"
        />
      </Dropdown>
    </FormGroup>

    <FormGroup
      v-if="hasTime"
      :label="$t('automaticSnapshots.timeLabel')"
      :error="errors.time"
      required
      class="margin-top-2"
    >
      <FormInput v-model="values.time" placeholder="02:00" />
      <template #error>{{ $t('automaticSnapshots.timeFormatError') }}</template>
    </FormGroup>

    <FormGroup
      v-if="values.interval !== 'MINUTE'"
      :label="$t('automaticSnapshots.timezoneLabel')"
      :error="errors.timezone"
      required
      class="margin-top-2"
    >
      <PaginatedDropdown
        :value="values.timezone"
        :fetch-page="fetchTimezonePage"
        :add-empty-item="false"
        :initial-display-name="values.timezone"
        :fetch-on-open="true"
        :debounce-time="20"
        :page-size="PAGE_SIZE"
        :fixed-items="true"
        @input="(timezone) => (values.timezone = timezone)"
      />
    </FormGroup>

    <p class="automatic-snapshot-schedule-form__note">
      {{ $t('automaticSnapshots.maxSnapshotsNote') }}
    </p>

    <div class="actions">
      <div class="align-right">
        <Button type="primary" size="large" :loading="loading">
          {{ $t('automaticSnapshots.save') }}
        </Button>
      </div>
    </div>
  </form>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import moment from '@baserow/modules/core/moment'
import PaginatedDropdown from '@baserow/modules/core/components/PaginatedDropdown'
import {
  WEEKDAYS,
  buildPayload,
  listPermittedIntervals,
  getDefaultValues,
  getMinimumMinutes,
  validateValues,
  valuesFromSchedule,
} from '@baserow/modules/workspace_automation/utils/automaticSnapshots'

const PAGE_SIZE = 50

const props = defineProps({
  // The schedule to edit, `null` for a new one.
  schedule: { type: Object, required: false, default: null },
  minIntervalMinutes: { type: Number, required: false, default: 60 },
  loading: { type: Boolean, required: false, default: false },
})
const emit = defineEmits(['submit'])

const values = reactive(
  props.schedule
    ? valuesFromSchedule(props.schedule, props.minIntervalMinutes)
    : getDefaultValues(props.minIntervalMinutes)
)
const errors = ref({})
const weekdays = WEEKDAYS

const intervals = computed(() =>
  listPermittedIntervals(props.minIntervalMinutes)
)
const minimumMinutes = computed(() =>
  getMinimumMinutes(props.minIntervalMinutes)
)
const hasTime = computed(() =>
  ['DAY', 'WEEK', 'MONTH'].includes(values.interval)
)

const fetchTimezonePage = (page, search) => {
  const start = (page - 1) * PAGE_SIZE
  const results = moment.tz
    .names()
    .filter((tz) => tz.toLowerCase().includes((search || '').toLowerCase()))
  return {
    data: {
      count: results.length,
      next: results.length > start + PAGE_SIZE ? page + 1 : null,
      previous: page > 1 ? page - 1 : null,
      results: results
        .slice(start, start + PAGE_SIZE)
        .map((timezone) => ({ id: timezone, value: timezone })),
    },
  }
}

const submit = () => {
  errors.value = validateValues(values, props.minIntervalMinutes)
  if (Object.keys(errors.value).length === 0) {
    emit('submit', buildPayload(values))
  }
}
</script>
