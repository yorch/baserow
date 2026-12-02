export default (client) => ({
  get(fieldId) {
    return client.get(`/field-permissions/${fieldId}/`)
  },
  update(fieldId, values) {
    return client.patch(`/field-permissions/${fieldId}/`, values)
  },
  listSubjects(fieldId, { search = '', page = 1 } = {}) {
    return client.get(`/field-permissions/${fieldId}/subjects/`, {
      params: { page, ...(search && { search }) },
    })
  },
})
