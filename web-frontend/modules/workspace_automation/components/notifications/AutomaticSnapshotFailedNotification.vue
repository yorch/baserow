<template>
  <div class="notification-panel__notification-link">
    <div class="notification-panel__notification-content-title">
      <i18n-t
        scope="global"
        keypath="automaticSnapshotFailedNotification.title"
        tag="span"
      >
        <template #name>
          <strong>{{ notification.data.application_name }}</strong>
        </template>
      </i18n-t>
    </div>
    <div class="notification-panel__notification-content-desc">
      {{ notification.data.error }}
    </div>
  </div>
</template>

<script>
import notificationContent from '@baserow/modules/core/mixins/notificationContent'

export default {
  name: 'AutomaticSnapshotFailedNotification',
  mixins: [notificationContent],
}
</script>
