import { existsSync } from 'node:fs'
import { defineNuxtModule, addPlugin, createResolver } from 'nuxt/kit'
import { locales } from '../../config/locales.js'

export default defineNuxtModule({
  meta: {
    name: '@baserow/assistant',
    configKey: 'assistant',
  },
  setup(options, nuxt) {
    const { resolve } = createResolver(import.meta.url)

    addPlugin(resolve('./plugin.js'))

    nuxt.hook('i18n:registerModule', (register) => {
      register({
        langDir: resolve('./locales'),
        locales: locales.filter(({ file }) =>
          existsSync(resolve('./locales', file))
        ),
      })
    })

    nuxt.options.css.push(resolve('./assets/scss/default.scss'))
  },
})
