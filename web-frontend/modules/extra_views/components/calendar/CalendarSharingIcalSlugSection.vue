<template>
  <div v-if="view.ical_public" class="view-sharing__shared-link">
    <div class="view-sharing__shared-link-title">
      {{ $t('calendarViewType.sharedViewTitle') }}
    </div>
    <div class="view-sharing__shared-link-description">
      {{ $t('calendarViewType.sharedViewDescription') }}
    </div>
    <div class="view-sharing__shared-link-content">
      <div class="view-sharing__shared-link-url">
        {{ view.ical_feed_url }}
      </div>
      <a
        v-tooltip="$t('shareViewLink.copyURL')"
        class="view-sharing__shared-link-action"
        @click="copy"
      >
        <i class="iconoir-copy" />
      </a>
      <a
        v-if="!readOnly"
        v-tooltip="$t('shareViewLink.rotateSlug')"
        class="view-sharing__shared-link-action"
        @click="rotateModal.show()"
      >
        <i class="iconoir-refresh-double" />
      </a>
    </div>
    <ViewRotateSlugModal
      ref="rotateModal"
      :view="view"
      :service="calendarService"
    />
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useNuxtApp } from '#imports'
import { copyToClipboard } from '@baserow/modules/database/utils/clipboard'
import ViewRotateSlugModal from '@baserow/modules/database/components/view/ViewRotateSlugModal'
import { CalendarService } from '@baserow/modules/extra_views/services/view'

const props = defineProps({
  view: { type: Object, required: true },
  readOnly: { type: Boolean, required: false, default: false },
})
defineEmits(['update-view'])

const { $client } = useNuxtApp()
const rotateModal = ref(null)
const calendarService = CalendarService($client)

const copy = () => copyToClipboard(props.view.ical_feed_url)
</script>
