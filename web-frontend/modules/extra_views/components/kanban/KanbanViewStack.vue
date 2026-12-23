<template>
  <div
    class="kanban-view-stack"
    :class="{ 'kanban-view-stack--dragging': dragging }"
    @mouseenter="$emit('stack-enter', stackId)"
  >
    <div class="kanban-view-stack__head">
      <div
        v-if="option"
        class="kanban-view-stack__title"
        :class="'background-color--' + option.color"
      >
        {{ option.value }}
      </div>
      <div v-else class="kanban-view-stack__title">
        {{ $t('kanbanViewStack.uncategorized') }}
      </div>
      <span class="kanban-view-stack__count">{{ count }}</span>
      <a
        v-if="!readOnly"
        ref="contextLink"
        class="kanban-view-stack__more"
        @click="context.toggle(contextLink, 'bottom', 'right', 4)"
      >
        <i class="iconoir-more-horiz"></i>
      </a>
      <KanbanViewStackContext
        v-if="!readOnly"
        ref="context"
        :option="option"
        :stack-id="stackId"
        :can-create-row="canCreateRow"
        :can-edit-stack="canEditStack"
        @create-row="$emit('create-row', stackId)"
        @edit="$emit('edit-stack', option)"
        @delete="$emit('delete-stack', option)"
      />
    </div>
    <div ref="scroll" class="kanban-view-stack__cards" @scroll="onScroll">
      <RowCard
        v-for="row in rows"
        :key="'card-' + row.id"
        :fields="cardFields"
        :row="row"
        :workspace-id="workspaceId"
        :cover-image-field="coverImageField"
        :decorations-by-place="decorationsByPlace"
        class="kanban-view-stack__card"
        :class="{
          'kanban-view-stack__card--dragging': draggingRowId === row.id,
        }"
        @mousedown="$emit('card-down', $event, row)"
        @mouseenter="$emit('card-enter', row, stackId)"
      />
      <div v-if="loading" class="loading-spinner"></div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import RowCard from '@baserow/modules/database/components/card/RowCard'
import KanbanViewStackContext from '@baserow/modules/extra_views/components/kanban/KanbanViewStackContext'

const props = defineProps({
  option: { type: Object, required: false, default: null },
  stackId: { type: String, required: true },
  stack: { type: Object, required: true },
  cardFields: { type: Array, required: true },
  coverImageField: { type: Object, required: false, default: null },
  decorationsByPlace: { type: Object, required: false, default: () => ({}) },
  workspaceId: { type: Number, required: true },
  draggingRowId: { type: Number, required: false, default: null },
  readOnly: { type: Boolean, required: false, default: false },
  canCreateRow: { type: Boolean, required: false, default: false },
  canEditStack: { type: Boolean, required: false, default: true },
})
const emit = defineEmits([
  'stack-enter',
  'card-down',
  'card-enter',
  'create-row',
  'edit-stack',
  'delete-stack',
  'fetch-more',
])

const contextLink = ref(null)
const context = ref(null)
const scroll = ref(null)

const rows = computed(() => props.stack.results)
const count = computed(() => props.stack.count)
const loading = computed(() => !!props.stack.loading)
const dragging = computed(() => props.draggingRowId !== null)

const onScroll = () => {
  const el = scroll.value
  if (el && el.scrollTop + el.clientHeight >= el.scrollHeight - 100) {
    emit('fetch-more', props.stackId)
  }
}
</script>
