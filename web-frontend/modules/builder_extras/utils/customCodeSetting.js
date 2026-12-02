/**
 * The key of the error message of an invalid URL of an external script, `null`
 * when it's valid. Only absolute http(s) URLs can be loaded by the pages.
 */
export const getScriptUrlError = (url) => {
  if (!url || !String(url).trim()) {
    return 'customCodeSetting.urlRequired'
  }
  try {
    const { protocol } = new URL(url)
    return ['http:', 'https:'].includes(protocol)
      ? null
      : 'customCodeSetting.urlInvalid'
  } catch {
    return 'customCodeSetting.urlInvalid'
  }
}

/** The scripts as the API expects them, without the ones of the form state. */
export const getScriptsPayload = (scripts) =>
  scripts.map(({ type, url, load_type: loadType, crossorigin }) => ({
    type,
    url: url.trim(),
    load_type: type === 'javascript' ? loadType || '' : '',
    crossorigin: crossorigin || '',
  }))
