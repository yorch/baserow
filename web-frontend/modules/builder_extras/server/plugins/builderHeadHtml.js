/**
 * Adds the custom head HTML of a builder application to the rendered page, as
 * the fragment the author wrote, so the order and inline scripts are kept.
 */
export default (nitroApp) => {
  nitroApp.hooks.hook('render:html', (html, { event }) => {
    const fragment = event.context.baserowBuilderHeadHtml
    if (fragment && (event.res.status ?? 200) < 400) {
      html.head.push(fragment)
    }
  })
}
