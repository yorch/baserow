import { registerRealtimeEvents } from '@baserow/modules/row_comments/realtime'

export default defineNuxtPlugin({
  name: 'row_comments-realtime',
  dependsOn: ['realtime'],
  setup(nuxtApp) {
    registerRealtimeEvents(nuxtApp.$realtime)
  },
})
