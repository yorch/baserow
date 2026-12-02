export default (client) => {
  return {
    fetchAll() {
      return client.get('/admin/auth-provider/')
    },
    create(type, values) {
      return client.post('/admin/auth-provider/', { type, ...values })
    },
    update(authProviderId, values) {
      return client.patch(`/admin/auth-provider/${authProviderId}/`, values)
    },
    delete(authProviderId) {
      return client.delete(`/admin/auth-provider/${authProviderId}/`)
    },
    fetchNextProviderId() {
      return client.get('/admin/auth-provider/next-id/')
    },
  }
}
