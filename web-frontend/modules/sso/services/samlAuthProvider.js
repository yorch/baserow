export default (client) => {
  return {
    /**
     * Asks for the URL that starts the SAML login of the given email address.
     */
    getLoginUrl(email, original = null, extraParams = {}) {
      const params = { email, ...extraParams }
      if (original) {
        params.original = original
      }
      return client.get('/sso/saml/login-url/', { params })
    },
  }
}
