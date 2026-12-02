export default (client) => ({
  get(agentId) {
    return client.get(`/agent/${agentId}/permissions/`)
  },
  update(agentId, capability, role, subjects = []) {
    return client.put(`/agent/${agentId}/permissions/${capability}/`, {
      role,
      subjects,
    })
  },
  options(agentId, { search = '', excludeUserIds = [] } = {}) {
    return client.get(`/agent/${agentId}/permissions/options/`, {
      params: { search, exclude_user_ids: excludeUserIds.join(',') },
    })
  },
})
