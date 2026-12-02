import { registerRealtimeEvents } from '@baserow/modules/access_security/realtime'

export default defineNuxtPlugin({
  name: 'access_security-realtime',
  dependsOn: ['realtime'],
  setup(nuxtApp) {
    registerRealtimeEvents(nuxtApp.$realtime)
  },
})
