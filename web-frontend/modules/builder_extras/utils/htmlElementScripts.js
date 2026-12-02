const isModuleScript = (script) =>
  (script.getAttribute('type') || '').toLowerCase() === 'module'

/**
 * Setting `innerHTML` never runs the scripts it contains. This replaces every
 * `<script>` below the host with a fresh copy, in document order, which makes
 * the browser run it. A classic external script is awaited before the next
 * one runs, like the browser does for the scripts of a parsed document.
 *
 * @param {Element} host The element whose HTML has just been rendered.
 * @returns {{ promise: Promise<void>, cancel: Function }} `cancel` stops the
 *   scripts that haven't run yet, for when the HTML is rendered again or the
 *   element is unmounted.
 */
export const runEmbeddedScripts = (host) => {
  let cancelled = false
  const scripts = Array.from(host.querySelectorAll('script'))

  const run = async () => {
    for (const original of scripts) {
      if (cancelled) {
        return
      }
      const script = host.ownerDocument.createElement('script')
      for (const { name, value } of Array.from(original.attributes)) {
        script.setAttribute(name, value)
      }
      script.text = original.textContent

      const waits =
        original.hasAttribute('src') &&
        !original.hasAttribute('async') &&
        !original.hasAttribute('defer') &&
        !isModuleScript(original)
      let loaded = null
      if (waits) {
        // Dynamically inserted scripts are async unless told otherwise.
        script.async = false
        loaded = new Promise((resolve) => {
          script.addEventListener('load', resolve, { once: true })
          script.addEventListener('error', resolve, { once: true })
        })
      }
      original.replaceWith(script)
      if (loaded) {
        await loaded
      }
    }
  }

  return { promise: run(), cancel: () => (cancelled = true) }
}
