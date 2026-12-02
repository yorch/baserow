<template>
  <div class="row-comments">
    <div v-if="!loaded && loading" class="loading-absolute-center" />
    <template v-else>
      <div class="row-comments__body">
        <InfiniteScroll
          v-if="comments.length > 0"
          :current-count="currentCount"
          :max-count="totalCount"
          :loading="loading"
          :reverse="true"
          :render-end="false"
          @load-next-page="loadNextPage"
        >
          <div v-for="(comment, index) in comments" :key="comment.id">
            <div
              v-if="shouldDisplayDateSeparator(comments, 'created_on', index)"
              class="row-comments__day-separator"
            >
              <span>{{ formatDateSeparator(comment.created_on) }}</span>
            </div>
            <RowComment
              :comment="comment"
              :workspace-id="database.workspace.id"
              :view-id="view ? view.id : null"
              :can-update="canUpdate"
              :can-delete="canDelete"
            />
          </div>
        </InfiniteScroll>
        <div v-else class="row-comments__empty">
          <i class="row-comments__empty-icon iconoir-multi-bubble"></i>
          <div class="row-comments__empty-text">
            {{
              canCreate
                ? $t('rowCommentSidebar.noComment')
                : $t('rowCommentSidebar.readOnlyNoComment')
            }}
          </div>
        </div>
      </div>
      <div v-if="canCreate" class="row-comments__footer">
        <RichTextEditor
          :key="editorKey"
          v-model="newMessage"
          class="row-comments__editor"
          :mentionable-users="mentionableUsers"
          :placeholder="$t('rowCommentSidebar.comment')"
          :enter-stop-edit="true"
          @stop-edit="post"
        />
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useStore } from 'vuex'
import InfiniteScroll from '@baserow/modules/core/components/helpers/InfiniteScroll.vue'
import RichTextEditor from '@baserow/modules/core/components/editor/RichTextEditor.vue'
import RowComment from '@baserow/modules/row_comments/components/row_comments/RowComment.vue'
import { notifyIf } from '@baserow/modules/core/utils/error'
import {
  shouldDisplayDateSeparator,
  formatDateSeparator,
} from '@baserow/modules/database/utils/date'
import { isEmptyProseMirrorDocument } from '@baserow/modules/row_comments/utils/message'

const props = defineProps({
  database: { type: Object, required: true },
  table: { type: Object, required: true },
  row: { type: Object, required: true },
  view: { type: Object, default: null },
  // Passed by the row modal, not needed here.
  fields: { type: Array, default: () => [] },
})

const store = useStore()
const { $hasPermission } = useNuxtApp()

const newMessage = ref('')
// Changing the key empties the editor after a comment was posted.
const editorKey = ref(0)

const comments = computed(() => store.getters['row_comments/getSortedComments'])
const loading = computed(() => store.getters['row_comments/getLoading'])
const loaded = computed(() => store.getters['row_comments/getLoaded'])
const currentCount = computed(
  () => store.getters['row_comments/getCurrentCount']
)
const totalCount = computed(() => store.getters['row_comments/getTotalCount'])

const workspaceId = computed(() => props.database.workspace.id)
const mentionableUsers = computed(() =>
  store.getters['workspace/getCollaborators'](workspaceId.value)
)

const can = (operation) => {
  const tableOperation = `database.table.${operation}`
  const viewOperation = `database.table.view.${operation}`
  return (
    $hasPermission(tableOperation, props.table, workspaceId.value) ||
    (props.view != null &&
      $hasPermission(viewOperation, props.view, workspaceId.value))
  )
}
const canCreate = computed(() => can('create_comment'))
const canUpdate = computed(() => can('update_comment'))
const canDelete = computed(() => can('delete_comment'))

const viewId = computed(() => (props.view ? props.view.id : null))

const load = async () => {
  // A row id that isn't an integer is a row that isn't created in the backend yet,
  // so it can't have comments.
  if (!Number.isInteger(props.row.id)) return
  try {
    await store.dispatch('row_comments/fetchRowComments', {
      tableId: props.table.id,
      rowId: props.row.id,
      viewId: viewId.value,
    })
  } catch (error) {
    notifyIf(error, 'application')
  }
}

const loadNextPage = async () => {
  try {
    await store.dispatch('row_comments/fetchNextSetOfComments', {
      tableId: props.table.id,
      rowId: props.row.id,
      viewId: viewId.value,
    })
  } catch (error) {
    notifyIf(error, 'application')
  }
}

const post = async () => {
  const message = newMessage.value
  if (isEmptyProseMirrorDocument(message)) return
  newMessage.value = ''
  editorKey.value += 1
  try {
    await store.dispatch('row_comments/postComment', {
      tableId: props.table.id,
      rowId: props.row.id,
      message,
      viewId: viewId.value,
    })
  } catch (error) {
    // Give the text back so nothing typed is lost.
    newMessage.value = message
    editorKey.value += 1
    notifyIf(error, 'application')
  }
}

watch(() => props.row.id, load, { immediate: true })
</script>
