import { existsSync } from 'node:fs'
import { defineNuxtModule, addPlugin, createResolver } from 'nuxt/kit'
import { locales } from '../../config/locales.js'

export default defineNuxtModule({
  meta: {
    name: '@baserow/date_dependency',
    configKey: 'dateDependency',
  },
  setup(options, nuxt) {
    const { resolve } = createResolver(import.meta.url)

    addPlugin({ src: resolve('./plugin.js') })

    nuxt.hook('i18n:registerModule', (register) => {
      register({
        langDir: resolve('./locales'),
        locales: locales.filter(({ file }) =>
          existsSync(resolve('./locales', file))
        ),
      })
    })

    // The styles of the date dependency modal, icon and timeline connections.
    nuxt.options.css.push(resolve('./assets/scss/default.scss'))
  },
})
