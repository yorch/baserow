<template>
  <ButtonText
    v-if="!view.ical_public"
    icon="iconoir-calendar"
    @click.stop="update(true)"
  >
    {{ $t('calendarViewType.sharedViewEnableSyncToExternalCalendar') }}
  </ButtonText>
  <ButtonText
    v-else-if="location === 'footer'"
    icon="iconoir-cancel"
    @click.stop="update(false)"
  >
    {{ $t('calendarViewType.sharedViewDisableSyncToExternalCalendar') }}
  </ButtonText>
</template>

<script setup>
import { useStore } from 'vuex'
import { notifyIf } from '@baserow/modules/core/utils/error'

const props = defineProps({
  view: { type: Object, required: true },
  location: { type: String, required: false, default: 'create' },
})
defineEmits(['update-view'])

const store = useStore()

const update = async (icalPublic) => {
  const view = props.view
  store.dispatch('view/setItemLoading', { view, value: true })
  try {
    await store.dispatch('view/update', {
      view,
      values: { ical_public: icalPublic },
    })
  } catch (error) {
    notifyIf(error, 'view')
  }
  store.dispatch('view/setItemLoading', { view, value: false })
}
</script>
