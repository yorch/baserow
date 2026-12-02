import { defineNuxtModule, addPlugin, createResolver } from 'nuxt/kit'
import { locales } from '../../config/locales.js'

export default defineNuxtModule({
  meta: {
    name: '@baserow/semantic_search',
    configKey: 'semanticSearch',
  },
  setup(options, nuxt) {
    const { resolve } = createResolver(import.meta.url)

    addPlugin(resolve('./plugin.js'))
    addPlugin(resolve('./plugins/realtime.js'))

    nuxt.hook('i18n:registerModule', (register) => {
      register({
        langDir: resolve('./locales'),
        // Only English is maintained here, the other languages come from Weblate.
        locales: locales.filter(({ file }) => file === 'en.json'),
      })
    })

    // Added as its own entry rather than replacing core's, so it lands after
    // core's default.scss.
    nuxt.options.css.push(resolve('./assets/scss/default.scss'))
  },
})
