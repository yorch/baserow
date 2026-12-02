<template>
  <a
    v-if="count > 0 && canListComments"
    class="grid-view__row-more row-comments-expand-button"
    :title="$t('rowComment.commentsCount', { count })"
    @click="emit('edit-modal')"
  >
    <span v-if="count < 100" class="row-comments-expand-button__count">
      {{ count }}
    </span>
    <i v-else class="iconoir-multi-bubble"></i>
  </a>
  <GridViewRowExpandButton v-else @edit-modal="emit('edit-modal')" />
</template>

<script setup>
import { computed } from 'vue'
import GridViewRowExpandButton from '@baserow/modules/database/components/view/grid/GridViewRowExpandButton.vue'

const props = defineProps({
  row: { type: Object, required: true },
  workspaceId: { type: Number, required: true },
  table: { type: Object, required: true },
})
const emit = defineEmits(['edit-modal'])

const { $hasPermission } = useNuxtApp()

const count = computed(() => props.row._?.metadata?.row_comment_count || 0)
const canListComments = computed(() =>
  $hasPermission('database.table.list_comments', props.table, props.workspaceId)
)
</script>
