import {
  getHeadHtmlUrl,
  parseHeadHtml,
} from '@baserow/modules/builder_extras/utils/customCode'

export const HEAD_HTML_STATE_KEY = 'builder-extras-head-html'

/**
 * Fetches the custom head HTML of the application. This is only called on the
 * server, because the head HTML must be part of the rendered page. It never throws,
 * a failing request means the page renders without the head HTML.
 *
 * @returns {Promise<string>} The HTML, empty when there is none.
 */
export const fetchHeadHtml = async ({
  fetcher,
  backendUrl,
  builder,
  mode,
  headers = {},
}) => {
  if (!builder || builder.untrusted_content) {
    return ''
  }
  if (mode !== 'preview' && !builder.has_head_html) {
    return ''
  }
  try {
    const response = await fetcher(
      getHeadHtmlUrl({ backendUrl, builder, mode }),
      { headers }
    )
    return typeof response?.html === 'string' ? response.html : ''
  } catch {
    return ''
  }
}

export { parseHeadHtml }
