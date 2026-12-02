<template>
  <div
    ref="rootElement"
    class="row-comment"
    :class="{
      'row-comment--own': isOwn,
      'row-comment--trashed': comment.trashed,
      'row-comment--pending': isPending,
    }"
  >
    <div v-if="!isOwn" class="row-comment__avatar">
      <div
        v-if="isIdentity"
        role="img"
        :aria-label="$t('subjectType.identity')"
        :title="$t('subjectType.identity')"
      >
        <component
          :is="subjectAvatar"
          :subject="{ id: comment.user_id, first_name: comment.first_name }"
          size="medium"
        />
      </div>
      <div v-else class="row-comment__initials">
        {{ initials }}
      </div>
    </div>
    <div class="row-comment__content">
      <div class="row-comment__header">
        <span class="row-comment__author">{{ authorName }}</span>
        <time class="row-comment__time" :title="tooltip">{{ time }}</time>
        <span
          v-if="comment.edited && !comment.trashed"
          class="row-comment__edited"
        >
          {{ $t('rowComment.editedSuffix') }}
        </span>
        <span v-if="pendingLabel" class="row-comment__pending">
          {{ pendingLabel }}
        </span>
        <a
          v-if="showMenu"
          ref="menuTrigger"
          class="row-comment__menu-trigger"
          @click="openMenu"
        >
          <i class="iconoir-more-horiz"></i>
        </a>
      </div>
      <div v-if="comment.trashed" class="row-comment__trashed">
        {{ $t('rowComment.commentTrashed') }}
      </div>
      <template v-else>
        <RichTextEditor
          v-model="draft"
          class="row-comment__message"
          :editable="editing"
          :mentionable-users="mentionableUsers"
          :enter-stop-edit="editing"
          @stop-edit="save"
        />
        <div v-if="editing" class="row-comment__edit-actions">
          <Button type="secondary" size="small" @click="cancel">
            {{ $t('action.cancel') }}
          </Button>
          <Button size="small" :disabled="!isDirty" @click="save">
            {{ $t('rowComment.save') }}
          </Button>
        </div>
      </template>
    </div>
    <RowCommentContext
      v-if="showMenu"
      ref="context"
      :can-update="canUpdate"
      :can-delete="canDelete && !comment.isTemporary"
      @edit="startEditing"
      @delete="remove"
    />
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useStore } from 'vuex'
import { onClickOutside } from '@vueuse/core'
import moment from '@baserow/modules/core/moment'
import { notifyIf } from '@baserow/modules/core/utils/error'
import RichTextEditor from '@baserow/modules/core/components/editor/RichTextEditor.vue'
import RowCommentContext from '@baserow/modules/row_comments/components/row_comments/RowCommentContext.vue'

const props = defineProps({
  comment: { type: Object, required: true },
  workspaceId: { type: Number, required: true },
  viewId: { type: Number, default: null },
  canUpdate: { type: Boolean, default: false },
  canDelete: { type: Boolean, default: false },
})

const store = useStore()
const { $registry, $i18n } = useNuxtApp()

const context = ref(null)
const menuTrigger = ref(null)
const editing = ref(false)
const draft = ref(props.comment.message)
const rootElement = ref(null)

const userId = computed(() => store.getters['auth/getUserId'])
const isOwn = computed(
  () => props.comment.user_id != null && props.comment.user_id === userId.value
)
const isIdentity = computed(() => props.comment.user_type === 'identity')
const subjectAvatar = computed(
  () => $registry.get('subject', 'auth.User').avatarComponent
)
const authorName = computed(() => {
  if (isOwn.value) return $i18n.t('rowComment.you')
  return props.comment.first_name || $i18n.t('rowComment.anonymous')
})
const initials = computed(() =>
  (props.comment.first_name || '?').slice(0, 1).toUpperCase()
)
const mentionableUsers = computed(() =>
  store.getters['workspace/getCollaborators'](props.workspaceId)
)

const isPending = computed(
  () =>
    !!props.comment.isTemporary ||
    !!props.comment.isUpdating ||
    !!props.comment.isDeleting
)
const pendingLabel = computed(() => {
  if (props.comment.isTemporary) return $i18n.t('rowComment.creating')
  if (props.comment.isUpdating) return $i18n.t('rowComment.updating')
  if (props.comment.isDeleting) return $i18n.t('rowComment.deleting')
  return null
})

const time = computed(() =>
  moment.utc(props.comment.created_on).local().format('LT')
)
const tooltip = computed(() => {
  const format = (value) => moment.utc(value).local().format('L LT')
  let text = `${$i18n.t('rowComment.created')}: ${format(
    props.comment.created_on
  )}`
  if (props.comment.edited) {
    text += `\n${$i18n.t('rowComment.edited')}: ${format(
      props.comment.updated_on
    )}`
  }
  return text
})

// Only the author can change a comment, and not before the server knows it.
const showMenu = computed(
  () => isOwn.value && !props.comment.trashed && !props.comment.isTemporary
)
const isDirty = computed(
  () => JSON.stringify(draft.value) !== JSON.stringify(props.comment.message)
)

watch(
  () => props.comment.message,
  (message) => {
    if (!editing.value) draft.value = message
  }
)

const openMenu = () =>
  context.value.toggle(menuTrigger.value, 'bottom', 'right', 4)

const startEditing = () => {
  draft.value = props.comment.message
  editing.value = true
}
const cancel = () => {
  editing.value = false
  draft.value = props.comment.message
}
const save = async () => {
  if (!editing.value) return
  if (!isDirty.value) {
    cancel()
    return
  }
  const message = draft.value
  editing.value = false
  try {
    await store.dispatch('row_comments/updateComment', {
      tableId: props.comment.table_id,
      comment: props.comment,
      message,
      viewId: props.viewId,
    })
  } catch (error) {
    draft.value = props.comment.message
    notifyIf(error, 'application')
  }
}
const remove = async () => {
  try {
    await store.dispatch('row_comments/deleteComment', {
      tableId: props.comment.table_id,
      comment: props.comment,
      viewId: props.viewId,
    })
  } catch (error) {
    notifyIf(error, 'application')
  }
}

const stopClickOutside = onClickOutside(rootElement, () => {
  if (editing.value) cancel()
})
onBeforeUnmount(() => stopClickOutside?.())

defineExpose({ startEditing, cancel, save, remove })
</script>
