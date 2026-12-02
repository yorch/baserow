import { vi } from 'vitest'
import { useNuxtApp } from '#app'

import { registerRealtimeEvents } from '@baserow/modules/semantic_search/realtime'

describe('semantic search realtime events', () => {
  test('the status event updates the field in the store', () => {
    const callbacks = {}
    registerRealtimeEvents({
      registerEvent: (type, callback) => {
        callbacks[type] = callback
      },
    })
    const store = { commit: vi.fn() }

    callbacks.semantic_search_field_status_updated(
      { store },
      { field_id: 5, semantic_search_status: 'ready' }
    )

    expect(store.commit).toHaveBeenCalledWith('field/SET_ITEM_VALUES', {
      id: 5,
      values: { semantic_search_status: 'ready' },
    })
  })

  test('the event is registered in the app', () => {
    const { $realtime } = useNuxtApp()

    expect($realtime.events.semantic_search_field_status_updated).toHaveLength(
      1
    )
  })

  test('the status of a field in the store changes', () => {
    const { $store, $realtime } = useNuxtApp()
    $store.commit('field/ADD_ITEM', {
      id: 987654,
      type: 'text',
      semantic_search_status: 'indexing',
    })

    $realtime.events.semantic_search_field_status_updated[0](
      { store: $store },
      { field_id: 987654, semantic_search_status: 'ready' }
    )

    const field = $store.getters['field/getAll'].find((f) => f.id === 987654)
    expect(field.semantic_search_status).toBe('ready')
    $store.commit('field/DELETE_ITEM', 987654)
  })
})
