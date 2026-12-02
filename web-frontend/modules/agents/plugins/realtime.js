import { registerRealtimeEvents } from '@baserow/modules/agents/realtime'

export default defineNuxtPlugin({
  name: 'agents-realtime',
  dependsOn: ['realtime'],
  setup(nuxtApp) {
    registerRealtimeEvents(nuxtApp.$realtime)
  },
})
