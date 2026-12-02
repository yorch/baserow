export default (client) => {
  return {
    getApplication(applicationId) {
      return client.get(`/automatic-snapshots/application/${applicationId}/`)
    },
    createApplication(applicationId, values) {
      return client.post(
        `/automatic-snapshots/application/${applicationId}/`,
        values
      )
    },
    updateApplication(applicationId, values) {
      return client.patch(
        `/automatic-snapshots/application/${applicationId}/`,
        values
      )
    },
    deleteApplication(applicationId) {
      return client.delete(`/automatic-snapshots/application/${applicationId}/`)
    },
    getWorkspace(workspaceId) {
      return client.get(`/automatic-snapshots/workspace/${workspaceId}/`)
    },
    createWorkspace(workspaceId, values) {
      return client.post(
        `/automatic-snapshots/workspace/${workspaceId}/`,
        values
      )
    },
    updateWorkspace(workspaceId, values) {
      return client.patch(
        `/automatic-snapshots/workspace/${workspaceId}/`,
        values
      )
    },
    deleteWorkspace(workspaceId) {
      return client.delete(`/automatic-snapshots/workspace/${workspaceId}/`)
    },
    bulk(workspaceId, values) {
      return client.post(
        `/automatic-snapshots/workspace/${workspaceId}/bulk/`,
        values
      )
    },
  }
}
