import {
  defineNuxtModule,
  addPlugin,
  createResolver,
  extendPages,
} from 'nuxt/kit'
import { locales } from '../../config/locales.js'

export default defineNuxtModule({
  meta: {
    name: '@baserow/agents',
    configKey: 'agents',
  },
  setup(options, nuxt) {
    const { resolve } = createResolver(import.meta.url)

    addPlugin(resolve('./plugin.js'))
    addPlugin(resolve('./plugins/realtime.js'))

    extendPages((pages) => {
      pages.push({
        name: 'agent-public-chat',
        path: '/public/agent-chat/:slug([-\\w]+)',
        file: resolve('./pages/publicAgentChat.vue'),
      })
    })

    nuxt.hook('i18n:registerModule', (register) => {
      register({
        langDir: resolve('./locales'),
        // Only English is maintained here, the other languages come from Weblate.
        locales: locales.filter(({ file }) => file === 'en.json'),
      })
    })

    nuxt.options.css.push(resolve('./assets/scss/default.scss'))
  },
})
