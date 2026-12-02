<template>
  <div class="data-sync-periodic-interval-form">
    <FormGroup
      small-label
      required
      :label="$t('dataSyncPeriodicIntervalForm.interval')"
      class="margin-bottom-2"
    >
      <Dropdown
        v-model="interval"
        :disabled="disabled"
        size="large"
        @update:model-value="emitChange"
      >
        <DropdownItem
          v-for="option in intervalOptions"
          :key="option.value"
          :name="option.name"
          :value="option.value"
        />
      </Dropdown>
    </FormGroup>
    <FormGroup
      v-if="interval === 'DAILY'"
      small-label
      required
      :label="$t('dataSyncPeriodicIntervalForm.timeOfDay')"
      :helper-text="timezoneHelp"
      class="margin-bottom-2"
    >
      <FormInput
        v-model="time"
        type="time"
        size="large"
        :disabled="disabled"
        @update:model-value="emitChange"
      />
    </FormGroup>
    <FormGroup
      v-else-if="interval === 'HOURLY'"
      small-label
      required
      :label="$t('dataSyncPeriodicIntervalForm.minuteOfHour')"
      class="margin-bottom-2"
    >
      <FormInput
        v-model="minute"
        type="number"
        size="large"
        :disabled="disabled"
        @update:model-value="emitChange"
      />
    </FormGroup>
  </div>
</template>

<script setup>
import { computed, getCurrentInstance, ref } from 'vue'
import {
  localMinuteToUtcWhen,
  localTimeToUtc,
  utcTimeToLocal,
  utcWhenToLocalMinute,
} from '@baserow/modules/data_sync_types/utils/periodicInterval'

defineOptions({ name: 'DataSyncPeriodicIntervalForm' })

const props = defineProps({
  // The interval as returned by the backend, with `when` in UTC.
  defaultValues: { type: Object, required: false, default: () => ({}) },
  disabled: { type: Boolean, required: false, default: false },
})
const emit = defineEmits(['values-changed'])

const { proxy } = getCurrentInstance()

const intervalOptions = computed(() => [
  { name: proxy.$t('dataSyncPeriodicIntervalForm.manual'), value: 'MANUAL' },
  { name: proxy.$t('dataSyncPeriodicIntervalForm.daily'), value: 'DAILY' },
  { name: proxy.$t('dataSyncPeriodicIntervalForm.hourly'), value: 'HOURLY' },
])

const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone
const timezoneHelp = computed(() =>
  proxy.$t('dataSyncPeriodicIntervalForm.timezone', { timezone })
)

const interval = ref(props.defaultValues.interval || 'MANUAL')
const when = props.defaultValues.when
const time = ref(when ? utcTimeToLocal(when) : '00:00')
const minute = ref(when ? utcWhenToLocalMinute(when) : 0)

const getValues = () => {
  let utcWhen = null
  if (interval.value === 'DAILY') {
    utcWhen = localTimeToUtc(time.value || '00:00')
  } else if (interval.value === 'HOURLY') {
    const value = Math.min(59, Math.max(0, parseInt(minute.value, 10) || 0))
    utcWhen = localMinuteToUtcWhen(value)
  }
  return { interval: interval.value, when: utcWhen }
}

const emitChange = () => emit('values-changed', getValues())

defineExpose({ getValues })
</script>
