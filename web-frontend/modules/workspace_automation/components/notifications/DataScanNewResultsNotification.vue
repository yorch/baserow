<template>
  <nuxt-link
    class="notification-panel__notification-link"
    :to="route"
    @click="markAsReadAndHandleClick"
  >
    <div class="notification-panel__notification-content-title">
      <i18n-t
        scope="global"
        keypath="dataScanNewResultsNotification.title"
        :plural="notification.data.new_results_count"
        tag="span"
      >
        <template #count>
          <strong>{{ notification.data.new_results_count }}</strong>
        </template>
        <template #scanName>
          <strong>{{ notification.data.scan_name }}</strong>
        </template>
      </i18n-t>
    </div>
    <div class="notification-panel__notification-content-desc">
      {{ $t('dataScanNewResultsNotification.description') }}
    </div>
  </nuxt-link>
</template>

<script>
import notificationContent from '@baserow/modules/core/mixins/notificationContent'

export default {
  name: 'DataScanNewResultsNotification',
  mixins: [notificationContent],
  emits: ['close-panel'],
  methods: {
    handleClick() {
      this.$emit('close-panel')
    },
  },
}
</script>
