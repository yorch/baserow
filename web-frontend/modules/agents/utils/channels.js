const trimSlash = (url) => String(url || '').replace(/\/+$/, '')

/**
 * @param {string} webFrontendUrl The public url of the web frontend.
 * @param {string} slug The slug of a public chat or widget.
 * @returns {string} The link visitors open to chat.
 */
export function getPublicChatLink(webFrontendUrl, slug) {
  return `${trimSlash(webFrontendUrl)}/public/agent-chat/${encodeURIComponent(
    slug
  )}`
}

/**
 * @param {string} backendUrl The public url of the backend.
 * @param {string} slug The slug of a widget.
 * @returns {string} The script tag that puts the widget on a website.
 */
export function getEmbedCode(backendUrl, slug) {
  return `<script src="${trimSlash(
    backendUrl
  )}/api/agent/public-chat/${encodeURIComponent(slug)}/widget.js" async></script>`
}

/**
 * @param {string} password A password a member typed.
 * @param {number} minLength The shortest password the server accepts.
 * @returns {boolean} Whether the password can be sent.
 */
export const isPasswordValid = (password, minLength) =>
  password.length >= minLength

/**
 * @param {string} color A colour a member typed.
 * @returns {boolean} Whether it is empty or a `#rrggbb` colour.
 */
export const isColorValid = (color) =>
  color === '' || /^#[0-9a-fA-F]{6}$/.test(color)

/**
 * @param {string} color A `#rrggbb` colour that something is painted with.
 * @returns {string} Black or white, whichever is easier to read on the colour,
 *   judged by its relative luminance as the WCAG defines it.
 */
export function readableTextColor(color) {
  if (!/^#[0-9a-f]{6}$/i.test(color || '')) return '#ffffff'
  const [r, g, b] = [1, 3, 5].map((start) => {
    const channel = parseInt(color.slice(start, start + 2), 16) / 255
    return channel <= 0.03928
      ? channel / 12.92
      : ((channel + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.179 ? '#000000' : '#ffffff'
}
