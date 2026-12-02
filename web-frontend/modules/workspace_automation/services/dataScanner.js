export default (client) => {
  const base = '/admin/data-scanner'
  return {
    listScans({ page = 1, search = '', sorts = '' } = {}) {
      return client.get(`${base}/scans/`, {
        params: { page, ...(search && { search }), ...(sorts && { sorts }) },
      })
    },
    createScan(values) {
      return client.post(`${base}/scans/`, values)
    },
    updateScan(scanId, values) {
      return client.patch(`${base}/scans/${scanId}/`, values)
    },
    deleteScan(scanId) {
      return client.delete(`${base}/scans/${scanId}/`)
    },
    triggerScan(scanId) {
      return client.post(`${base}/scans/${scanId}/trigger/`)
    },
    listResults({ page = 1, search = '', scanId = null } = {}) {
      return client.get(`${base}/results/`, {
        params: {
          page,
          ...(search && { search }),
          ...(scanId && { scan_id: scanId }),
        },
      })
    },
    deleteResult(resultId) {
      return client.delete(`${base}/results/${resultId}/`)
    },
    exportResults(values) {
      return client.post(`${base}/results/export/`, values)
    },
    getWorkspaceStructure(workspaceId) {
      return client.get(`${base}/workspace-structure/${workspaceId}/`)
    },
  }
}
