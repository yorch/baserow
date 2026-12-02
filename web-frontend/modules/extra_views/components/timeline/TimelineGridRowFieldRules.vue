<template>
  <div class="timeline-grid-row-field-rules">
    <component
      :is="item.component"
      v-for="item in components"
      :key="'rule-' + item.rule.id"
      :rows="rows"
      :fields="fields"
      :rule="item.rule"
      :view="view"
      :width="width"
      :height="height"
      :store-prefix="storePrefix"
    />
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useStore } from 'vuex'
import { useNuxtApp } from '#imports'

const props = defineProps({
  // Buffer items, `[{ item: row, position: { top } }]`.
  rows: { type: Array, required: true },
  fields: { type: Array, required: true },
  view: { type: Object, required: true },
  database: { type: Object, required: true },
  width: { type: Number, required: true },
  height: { type: Number, required: true },
  storePrefix: { type: String, required: false, default: '' },
})

const store = useStore()
const { $registry } = useNuxtApp()

/**
 * The active and valid field rules of the table, for which another module has
 * registered a timeline component in the `timelineFieldRules` registry namespace.
 */
const components = computed(() => {
  const rules =
    store.getters['fieldRules/getRules']({ tableId: props.view.table_id }) || []
  return rules
    .filter((rule) => rule.is_active && rule.is_valid !== false)
    .map((rule) => {
      if (!$registry.exists('timelineFieldRules', rule.type)) {
        return null
      }
      const type = $registry.get('timelineFieldRules', rule.type)
      const component = type.getTimelineFieldRuleComponent(
        rule,
        props.view,
        props.database
      )
      return component ? { rule, component } : null
    })
    .filter((item) => item !== null)
})
</script>
