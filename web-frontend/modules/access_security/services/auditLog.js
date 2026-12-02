export default (client) => {
  const base = (admin) => (admin ? '/admin/audit-log' : '/audit-log')
  const scope = (workspaceId) =>
    workspaceId ? { workspace_id: workspaceId } : {}
  return {
    list({ admin = false, workspaceId = null, page = 1, filters = {} } = {}) {
      return client.get(`${base(admin)}/`, {
        params: { page, ...scope(workspaceId), ...filters },
      })
    },
    actors({ admin = false, workspaceId = null, search = '' } = {}) {
      return client.get(`${base(admin)}/actors/`, {
        params: { ...scope(workspaceId), ...(search && { search }) },
      })
    },
    actionTypes({ admin = false, workspaceId = null, search = '' } = {}) {
      return client.get(`${base(admin)}/action-types/`, {
        params: { ...scope(workspaceId), ...(search && { search }) },
      })
    },
    export({ admin = false, workspaceId = null, values = {} } = {}) {
      return client.post(`${base(admin)}/export/`, {
        ...values,
        ...(workspaceId && { filter_workspace_id: workspaceId }),
      })
    },
  }
}
