<template>
  <div class="row-edit-modal-comments-notification-mode">
    <a
      ref="trigger"
      class="row-edit-modal-comments-notification-mode__trigger"
      @click="context.toggle(trigger, 'bottom', 'right', 4)"
    >
      <i class="iconoir-bell"></i>
    </a>
    <Context
      ref="context"
      class="row-edit-modal-comments-notification-mode__context"
    >
      <ul class="context__menu">
        <li
          v-for="option in options"
          :key="option.mode"
          class="context__menu-item"
        >
          <a
            class="context__menu-item-link row-edit-modal-comments-notification-mode__option"
            :class="{
              'row-edit-modal-comments-notification-mode__option--active':
                option.mode === mode,
            }"
            @click="choose(option.mode)"
          >
            <div>
              <div class="row-edit-modal-comments-notification-mode__title">
                {{ option.title }}
              </div>
              <div
                class="row-edit-modal-comments-notification-mode__description"
              >
                {{ option.description }}
              </div>
            </div>
            <i
              v-if="option.mode === mode"
              class="row-edit-modal-comments-notification-mode__check iconoir-check"
            ></i>
          </a>
        </li>
      </ul>
    </Context>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useStore } from 'vuex'
import { notifyIf } from '@baserow/modules/core/utils/error'

const props = defineProps({
  database: { type: Object, required: true },
  table: { type: Object, required: true },
  row: { type: Object, required: true },
  view: { type: Object, default: null },
})

const store = useStore()
const { $i18n } = useNuxtApp()

const context = ref(null)
const trigger = ref(null)

// A row without a stored mode is notified about mentions only.
const mode = computed(
  () => props.row._?.metadata?.row_comments_notification_mode || 'mentions'
)

const options = computed(() => [
  {
    mode: 'mentions',
    title: $i18n.t('rowEditModalCommentNotificationMode.modeMentionsTitle'),
    description: $i18n.t(
      'rowEditModalCommentNotificationMode.modeMentionsDesc'
    ),
  },
  {
    mode: 'all',
    title: $i18n.t('rowEditModalCommentNotificationMode.modeAllTitle'),
    description: $i18n.t('rowEditModalCommentNotificationMode.modeAllDesc'),
  },
])

const choose = async (newMode) => {
  context.value.hide()
  if (newMode === mode.value) return
  try {
    await store.dispatch('row_comments/updateNotificationMode', {
      tableId: props.table.id,
      rowId: props.row.id,
      mode: newMode,
      previousMode: mode.value,
      viewId: props.view ? props.view.id : null,
    })
  } catch (error) {
    notifyIf(error, 'application')
  }
}
</script>
