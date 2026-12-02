<template>
  <nuxt-link
    class="notification-panel__notification-link"
    :to="route"
    @click="markAsReadAndHandleClick"
  >
    <div class="notification-panel__notification-content-title">
      <i18n-t
        scope="global"
        keypath="rowCommentMentionNotification.title"
        tag="span"
      >
        <template #sender>
          <strong v-if="sender">{{ sender }}</strong>
          <strong v-else
            ><s>{{
              $t('rowCommentMentionNotification.deletedUser')
            }}</s></strong
          >
        </template>
        <template #row>
          <strong>{{
            notification.data.row_name || notification.data.row_id
          }}</strong>
        </template>
        <template #table>
          <strong>{{ notification.data.table_name }}</strong>
        </template>
      </i18n-t>
    </div>
    <div class="notification-panel__notification-content-desc">
      <RichTextEditor
        :model-value="notification.data.message"
        :editable="false"
        :mentionable-users="collaborators"
      />
    </div>
  </nuxt-link>
</template>

<script>
import notificationContent from '@baserow/modules/core/mixins/notificationContent'
import RichTextEditor from '@baserow/modules/core/components/editor/RichTextEditor.vue'

export default {
  name: 'RowCommentMentionNotification',
  components: { RichTextEditor },
  mixins: [notificationContent],
  emits: ['close-panel'],
  computed: {
    collaborators() {
      return this.$store.getters['workspace/getCollaborators'](
        this.workspace.id
      )
    },
  },
  methods: {
    handleClick() {
      this.$emit('close-panel')
    },
  },
}
</script>
