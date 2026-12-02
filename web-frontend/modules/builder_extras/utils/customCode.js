/**
 * Helpers to turn the custom code of a builder application into entries of the
 * head of the page.
 */

const SCRIPT_TYPES = { STYLESHEET: 'stylesheet', JAVASCRIPT: 'javascript' }

/** The URL the custom CSS or JS of the application is served from. */
export const getCustomCodeUrl = ({ backendUrl, builder, mode, kind }) => {
  const base = (backendUrl || '').replace(/\/$/, '')
  if (mode === 'preview') {
    return `${base}/api/builder/preview/${builder.id}/custom-code/${kind}/`
  }
  return `${base}/api/builder_extras/builder/${builder.id}/${kind}/public/`
}

/** The URL the custom head HTML of the application is served from. */
export const getHeadHtmlUrl = ({ backendUrl, builder, mode }) =>
  getCustomCodeUrl({ backendUrl, builder, mode, kind: 'html' })

/**
 * Whether the application has any custom code. An application without trusted
 * content never has any, the backend doesn't serve it.
 */
export const hasCustomCode = (builder) => {
  if (!builder || builder.untrusted_content) {
    return false
  }
  return Boolean(
    builder.custom_code?.css ||
    builder.custom_code?.js ||
    builder.scripts?.length ||
    builder.has_head_html ||
    builder.head_html
  )
}

/**
 * Returns the head entries (`link`, `script`) of the custom CSS, the custom JS
 * and the external scripts of the application, in the format of `useHead`.
 *
 * When `restrictAuthorCode` is true (see `$isAuthorCodeRestricted`), the page is
 * served from a web frontend hostname where scripts could act as the logged-in
 * user, so only the stylesheets are added.
 */
export const getCustomCodeHeadEntries = ({
  backendUrl,
  builder,
  mode,
  restrictAuthorCode = false,
}) => {
  if (!builder || builder.untrusted_content) {
    return {}
  }

  const link = []
  const script = []

  if (builder.custom_code?.css) {
    link.push({
      rel: 'stylesheet',
      href: getCustomCodeUrl({ backendUrl, builder, mode, kind: 'css' }),
      key: 'builder-extras-custom-css',
    })
  }

  for (const entry of builder.scripts || []) {
    if (!entry.url) {
      continue
    }
    const crossorigin = entry.crossorigin || undefined
    if (entry.type === SCRIPT_TYPES.STYLESHEET) {
      link.push({ rel: 'stylesheet', href: entry.url, crossorigin })
    } else if (!restrictAuthorCode) {
      script.push({
        src: entry.url,
        crossorigin,
        defer: entry.load_type === 'defer' || undefined,
        async: entry.load_type === 'async' || undefined,
      })
    }
  }

  if (builder.custom_code?.js && !restrictAuthorCode) {
    script.push({
      src: getCustomCodeUrl({ backendUrl, builder, mode, kind: 'js' }),
      defer: true,
      key: 'builder-extras-custom-js',
    })
  }

  const result = {}
  if (link.length) {
    result.link = link
  }
  if (script.length) {
    result.script = script
  }
  return result
}

const ATTRIBUTE_REGEX =
  /([^\s"'<>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?/g

const parseAttributes = (source) => {
  const attributes = {}
  for (const match of source.matchAll(ATTRIBUTE_REGEX)) {
    const name = match[1]
    const value = match[2] ?? match[3] ?? match[4]
    attributes[name] = value === undefined ? true : value
  }
  return attributes
}

const HEAD_TAG_REGEX =
  /<(meta|link|base)\b([^>]*?)\/?>|<(script|style|title|noscript)\b([^>]*)>([\s\S]*?)<\/\3\s*>/gi

/**
 * Parses the custom head HTML of an application into the entries `useHead`
 * understands. Only elements that are allowed in the head are kept, anything
 * else is ignored.
 */
export const parseHeadHtml = (html) => {
  const result = { meta: [], link: [], script: [], style: [], noscript: [] }
  if (typeof html !== 'string' || !html.trim()) {
    return {}
  }

  for (const match of html.matchAll(HEAD_TAG_REGEX)) {
    const voidTag = match[1]?.toLowerCase()
    const pairedTag = match[3]?.toLowerCase()
    if (voidTag === 'meta') {
      result.meta.push(parseAttributes(match[2]))
    } else if (voidTag === 'link') {
      result.link.push(parseAttributes(match[2]))
    } else if (pairedTag === 'script') {
      const attributes = parseAttributes(match[4])
      if (match[5].trim()) {
        attributes.innerHTML = match[5]
      }
      result.script.push(attributes)
    } else if (pairedTag === 'style') {
      result.style.push({ ...parseAttributes(match[4]), innerHTML: match[5] })
    } else if (pairedTag === 'noscript') {
      result.noscript.push({
        ...parseAttributes(match[4]),
        innerHTML: match[5],
      })
    }
  }

  return Object.fromEntries(
    Object.entries(result).filter(([, entries]) => entries.length > 0)
  )
}
