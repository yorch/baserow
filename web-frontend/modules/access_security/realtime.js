/**
 * When the permissions of a field change, the permission object of the workspace
 * is stale. Reload it and let the interested components know through the bus.
 */
export const registerRealtimeEvents = (realtime) => {
  realtime.registerEvent(
    'field_permissions_updated',
    async ({ store, app }, data) => {
      const workspace = store.getters['workspace/get'](data.workspace_id)
      if (workspace !== undefined) {
        try {
          await store.dispatch('workspace/forceFetchPermissions', workspace)
        } catch (e) {
          // The next page load fetches the permissions again.
        }
      }
      app.$bus.$emit('field-permissions-updated', data)
    }
  )
}
