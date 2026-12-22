import { existsSync } from 'node:fs'
import {
  defineNuxtModule,
  addPlugin,
  createResolver,
  extendPages,
} from 'nuxt/kit'
import { locales } from '../../config/locales.js'

export default defineNuxtModule({
  meta: {
    name: '@baserow/rbac',
    configKey: 'rbac',
  },
  setup(options, nuxt) {
    const { resolve } = createResolver(import.meta.url)

    addPlugin({ src: resolve('./plugin.js') })
    addPlugin({ src: resolve('./plugins/realtime.js') })

    // The teams page is one more tab of the workspace settings of core.
    extendPages((pages) => {
      // The settings route lives inside the root route's children.
      const rootRoute = pages.find((page) => page.name === 'root')
      const settings =
        pages.find((page) => page.name === 'settings') ||
        rootRoute?.children?.find((page) => page.name === 'settings')
      if (!settings) {
        return
      }
      settings.children = settings.children || []
      if (!settings.children.some(({ name }) => name === 'settings-teams')) {
        settings.children.push({
          name: 'settings-teams',
          path: 'teams',
          file: resolve('./pages/settings/teams.vue'),
        })
      }
    })

    nuxt.hook('i18n:registerModule', (register) => {
      register({
        langDir: resolve('./locales'),
        locales: locales.filter(({ file }) =>
          existsSync(resolve('./locales', file))
        ),
      })
    })

    // The styles of this module come after the ones of core and database.
    nuxt.options.css.push(resolve('./assets/scss/default.scss'))
  },
})
