<template>
  <svg
    v-if="linkField"
    ref="svg"
    class="date-dependency-connection"
    :width="width + LEFT_OFFSET"
    :height="height"
  >
    <g
      v-for="connection in connections"
      :key="connection.key"
      class="date-dependency-connection__item"
      :class="{ 'date-dependency-connection__item--error': connection.error }"
    >
      <title>{{ connection.title }}</title>
      <path
        class="date-dependency-connection__hit"
        :d="connection.path"
        @click="canEdit && removeConnection(connection)"
      />
      <path class="date-dependency-connection__line" :d="connection.path" />
      <polygon
        class="date-dependency-connection__arrow"
        :points="connection.arrow"
      />
    </g>
    <template v-if="canEdit">
      <circle
        v-for="handle in handles"
        :key="'handle-' + handle.id"
        class="date-dependency-connection__handle"
        :cx="handle.x"
        :cy="handle.y"
        r="4"
        @mousedown.stop.prevent="startDrag(handle, $event)"
      />
    </template>
    <path v-if="drag" class="date-dependency-connection__drag" :d="dragPath" />
  </svg>
</template>

<script setup>
import { computed, inject, onBeforeUnmount, ref } from 'vue'
import { useStore } from 'vuex'
import { useNuxtApp } from '#imports'
import { notifyIf } from '@baserow/modules/core/utils/error'
import {
  CONNECTION_OFFSET,
  getConnectionError,
  getConnectionPath,
  roundedPath,
} from '@baserow/modules/date_dependency/utils/dateDependency'

const LEFT_OFFSET = 0

const props = defineProps({
  // Buffer items of the timeline, `[{ item: row, position: { top } }]`.
  rows: { type: Array, required: true },
  fields: { type: Array, required: true },
  rule: { type: Object, required: true },
  view: { type: Object, required: true },
  width: { type: Number, required: true },
  height: { type: Number, required: true },
  storePrefix: { type: String, required: false, default: '' },
})

const store = useStore()
const { $hasPermission, $i18n } = useNuxtApp()
// Provided by the grid of the timeline: the pixel geometry of the bar of an item.
const getRowPosition = inject('getRowPosition')

const svg = ref(null)
const drag = ref(null)

const fieldById = (id) => props.fields.find((field) => field.id === id)
const linkField = computed(() =>
  fieldById(props.rule.dependency_linkrow_field_id)
)
const key = (id) => (id ? `field_${id}` : null)

const getTable = () =>
  store.getters['table/getSelected'] || { id: props.view.table_id }

const canEdit = computed(() =>
  $hasPermission(
    'database.table.update_row',
    getTable(),
    store.getters['workspace/getSelected']?.id ?? null
  )
)

const positions = computed(() => {
  const map = new Map()
  for (const entry of props.rows) {
    const position = getRowPosition(entry)
    if (position) {
      map.set(entry.item.id, { entry, position })
    }
  }
  return map
})

const valuesOf = (row) => ({
  start: row[key(props.rule.start_date_field_id)],
  end: row[key(props.rule.end_date_field_id)],
  duration: row[key(props.rule.duration_field_id)],
})

const connections = computed(() => {
  const result = []
  if (!linkField.value) {
    return result
  }
  for (const { entry, position } of positions.value.values()) {
    const parents = entry.item[key(linkField.value.id)] || []
    for (const parentRef of parents) {
      const parent = positions.value.get(parentRef.id)
      if (!parent) {
        continue
      }
      const error = getConnectionError(
        valuesOf(parent.entry.item),
        valuesOf(entry.item)
      )
      result.push({
        key: `${parentRef.id}-${entry.item.id}`,
        parentId: parentRef.id,
        childId: entry.item.id,
        error,
        title: error
          ? $i18n.t(`dateDependency.${error}`)
          : $i18n.t('dateDependency.removeConnection'),
        ...getConnectionPath(parent.position, position),
      })
    }
  }
  return result
})

const handles = computed(() =>
  [...positions.value.entries()].map(([id, { position }]) => ({
    id,
    x: position.left + position.width,
    y: position.top + position.height / 2,
  }))
)

const getLabel = (row) => {
  const primary = props.fields.find((field) => field.primary)
  const value = primary ? row[key(primary.id)] : null
  return value === null || value === undefined ? '' : `${value}`
}

const updateLinks = async (child, value) => {
  const table = getTable()
  try {
    await store.dispatch(props.storePrefix + 'view/timeline/updateRowValue', {
      table,
      view: props.view,
      fields: props.fields,
      row: child,
      field: linkField.value,
      value,
      oldValue: child[key(linkField.value.id)],
    })
  } catch (error) {
    notifyIf(error, 'row')
  }
}

const removeConnection = (connection) => {
  const child = positions.value.get(connection.childId).entry.item
  const value = (child[key(linkField.value.id)] || []).filter(
    (item) => item.id !== connection.parentId
  )
  return updateLinks(child, value)
}

const addConnection = (parentId, childId) => {
  const parent = positions.value.get(parentId)?.entry.item
  const child = positions.value.get(childId)?.entry.item
  if (!parent || !child || parentId === childId) {
    return null
  }
  const current = child[key(linkField.value.id)] || []
  if (current.some((item) => item.id === parentId)) {
    return null
  }
  return updateLinks(child, [
    ...current,
    { id: parentId, value: getLabel(parent) },
  ])
}

const toLocal = (event) => {
  const rect = svg.value.getBoundingClientRect()
  return { x: event.clientX - rect.left, y: event.clientY - rect.top }
}

const dragPath = computed(() => {
  if (!drag.value) {
    return ''
  }
  const { from, to } = drag.value
  return roundedPath([
    from,
    { x: from.x + CONNECTION_OFFSET, y: from.y },
    { x: to.x, y: to.y },
  ])
})

const onMove = (event) => {
  drag.value = { ...drag.value, to: toLocal(event) }
}

const onUp = (event) => {
  const { fromId } = drag.value
  const point = toLocal(event)
  window.removeEventListener('mousemove', onMove)
  window.removeEventListener('mouseup', onUp)
  drag.value = null
  const target = [...positions.value.values()].find(
    ({ position }) =>
      point.y >= position.top && point.y < position.top + position.height
  )
  if (target) {
    addConnection(fromId, target.entry.item.id)
  }
}

const startDrag = (handle, event) => {
  const from = { x: handle.x, y: handle.y }
  drag.value = { fromId: handle.id, from, to: toLocal(event) }
  window.addEventListener('mousemove', onMove)
  window.addEventListener('mouseup', onUp)
}

onBeforeUnmount(() => {
  window.removeEventListener('mousemove', onMove)
  window.removeEventListener('mouseup', onUp)
})
</script>
