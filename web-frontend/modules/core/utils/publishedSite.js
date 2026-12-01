/**
 * The visitors of a published application are not Baserow users, and its owner
 * can't ask them for consent on our behalf.
 */

/**
 * Whether the hostname serves Baserow itself, as opposed to a published
 * application or the preview of the editor.
 *
 * @param {string} hostname The hostname of the current page.
 * @param {object} publicConfig The public runtime config.
 */
export const isWebFrontendHostname = (
  hostname,
  { publicWebFrontendUrl, extraPublicWebFrontendHostnames }
) =>
  new URL(publicWebFrontendUrl).hostname === hostname ||
  (extraPublicWebFrontendHostnames || []).includes(hostname)

/**
 * Whether the hostname serves the preview of the editor.
 *
 * @param {string} hostname The hostname of the current page.
 * @param {object} publicConfig The public runtime config.
 */
export const isBuilderPreviewHostname = (hostname, { builderPreviewUrl }) =>
  !!builderPreviewUrl && new URL(builderPreviewUrl).hostname === hostname
