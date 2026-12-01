/**
 * The private link of a template, `/template/<slug>/private-link/<token>`,
 * carries its token in the path, like the slug of a shared view. While the page of
 * the link is open, the token is sent with every API request in a header, like the
 * token of a password protected public view.
 */
export const PRIVATE_LINK_TOKEN_HEADER = 'Baserow-Template-Authorization'
const TOKEN_RE = /^[0-9a-f]{64}$/

/**
 * Whether the route is the page of a private link. The router matches the path
 * ignoring case, but a token is lowercase.
 */
export const isPrivateLinkPage = (route) =>
  route.name === 'template-private-link' && TOKEN_RE.test(route.params.token)

/**
 * The token of the private link whose page is open, if any.
 */
export const getOpenPrivateLinkToken = (nuxtApp) => {
  const route = nuxtApp.$router.currentRoute.value
  return isPrivateLinkPage(route) ? route.params.token : null
}

/**
 * An axios request interceptor that sends the token of the private link whose
 * page is open. A request that sends a token already, of a link opened before,
 * keeps it.
 */
export const addPrivateLinkTokenHeader = (nuxtApp) => (config) => {
  const token = getOpenPrivateLinkToken(nuxtApp)
  config.headers ||= {}
  if (token && !config.headers[PRIVATE_LINK_TOKEN_HEADER]) {
    config.headers[PRIVATE_LINK_TOKEN_HEADER] = token
  }
  return config
}
