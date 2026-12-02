<template>
  <div>
    <p v-if="dateFields.length === 0" class="warning">
      {{ $t('dateFieldSelectForm.noCompatibleDateFields') }}
    </p>
    <template v-else>
      <p>{{ $t('dateFieldSelectForm.dateField') }}</p>
      <RadioGroup
        :model-value="modelValue"
        vertical-layout
        :options="options"
        :disabled="loading"
        @input="$emit('update:modelValue', $event)"
      />
    </template>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useNuxtApp } from '#imports'
import { filterDateFields } from '@baserow/modules/extra_views/utils/timeline'

const props = defineProps({
  fields: { type: Array, required: true },
  modelValue: { type: Number, required: false, default: null },
  loading: { type: Boolean, required: false, default: false },
})
defineEmits(['update:modelValue'])

const { $registry } = useNuxtApp()

const dateFields = computed(() => filterDateFields($registry, props.fields))
const options = computed(() =>
  dateFields.value.map((field) => ({ value: field.id, name: field.name }))
)
</script>
