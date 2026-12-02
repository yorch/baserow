import { registerRealtimeEvents } from '@baserow/modules/semantic_search/realtime'

export default defineNuxtPlugin({
  name: 'semantic_search-realtime',
  dependsOn: ['realtime'],
  setup(nuxtApp) {
    registerRealtimeEvents(nuxtApp.$realtime)
  },
})
