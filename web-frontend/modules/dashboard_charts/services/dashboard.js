export default (client) => {
  return {
    /**
     * Changes the attributes of a dashboard that are not part of the public
     * sharing state, at the moment whether the Baserow logo is shown on the
     * shared dashboard.
     */
    updatePremiumAttributes(dashboardId, values) {
      return client.patch(`/dashboard/${dashboardId}/premium/`, values)
    },
  }
}
