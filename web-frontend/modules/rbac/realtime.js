/**
 * Registers the real time events of the roles. The backend sends
 * `permissions_updated` to the people whose roles, teams or role assignments
 * changed, so that they get their new permissions without reloading the page.
 */
export const registerRealtimeEvents = (realtime) => {
  realtime.registerEvent('permissions_updated', async ({ store }, data) => {
    const workspace = store.getters['workspace/get'](data.workspace_id)
    if (workspace === undefined) {
      return
    }
    await store.dispatch('workspace/forceFetchPermissions', workspace)
    store.dispatch('toast/setPermissionsUpdated', true)
  })
}
