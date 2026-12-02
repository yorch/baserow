/**
 * Registers the real time events of the agents module. When the participation rules
 * of an agent change, the permissions the member holds in the workspace change too,
 * so they are fetched again.
 */
export const registerRealtimeEvents = (realtime) => {
  realtime.registerEvent('permissions_updated', async ({ store }, data) => {
    const workspace = store.getters['workspace/get'](data.workspace_id)
    if (!workspace || !workspace._?.permissionsLoaded) return
    try {
      await store.dispatch('workspace/forceFetchPermissions', workspace)
    } catch {
      // The next load of the workspace fetches them again.
    }
  })
}
