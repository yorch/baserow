/**
 * Registers the real time events of semantic search. The status of the indexing of a
 * field changes while its values are indexed.
 */
export const registerRealtimeEvents = (realtime) => {
  realtime.registerEvent(
    'semantic_search_field_status_updated',
    ({ store }, data) => {
      store.commit('field/SET_ITEM_VALUES', {
        id: data.field_id,
        values: { semantic_search_status: data.semantic_search_status },
      })
    }
  )
}
