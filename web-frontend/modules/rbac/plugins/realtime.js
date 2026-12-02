import { registerRealtimeEvents } from '@baserow/modules/rbac/realtime'

export default defineNuxtPlugin({
  name: 'rbac-realtime',
  dependsOn: ['realtime'],
  setup(nuxtApp) {
    registerRealtimeEvents(nuxtApp.$realtime)
  },
})
