import { defineNuxtModule, addPlugin, createResolver } from 'nuxt/kit'
import { locales } from '../../config/locales.js'

export default defineNuxtModule({
  meta: {
    name: '@baserow/dashboard_charts',
    configKey: 'dashboardCharts',
  },
  setup(options, nuxt) {
    const { resolve } = createResolver(import.meta.url)

    addPlugin(resolve('./plugin.js'))

    // The styles of the chart components, next to the ones of the other modules.
    nuxt.options.css.push(resolve('./assets/scss/default.scss'))

    // Only English is maintained in the repository, Weblate adds the others.
    nuxt.hook('i18n:registerModule', (register) => {
      register({
        langDir: resolve('./locales'),
        locales: locales.filter(({ code }) => code === 'en'),
      })
    })
  },
})
