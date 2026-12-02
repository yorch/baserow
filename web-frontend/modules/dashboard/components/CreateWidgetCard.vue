<template>
  <ItemPickerCard
    v-tooltip="variation.description"
    :name="variation.name"
    :image="variation.createWidgetImage"
    :disabled="disabled"
    framed
    @click="widgetVariationSelected"
  />
</template>

<script>
import ItemPickerCard from '@baserow/modules/core/components/ItemPickerCard'

export default {
  name: 'CreateWidgetCard',
  components: { ItemPickerCard },
  props: {
    dashboard: {
      type: Object,
      required: true,
    },
    widgetType: {
      type: Object,
      required: true,
    },
    variation: {
      type: Object,
      required: true,
    },
    disabled: {
      type: Boolean,
      required: false,
      default: false,
    },
  },
  emits: ['widget-variation-selected'],
  methods: {
    widgetVariationSelected() {
      if (this.disabled) {
        return
      }

      this.$emit('widget-variation-selected', this.variation)
    },
  },
}
</script>
