import assistantStore from '@baserow/modules/assistant/store/assistant'
import { AssistantPlugin } from '@baserow/modules/assistant/plugins'
import { AssistantChatRunType } from '@baserow/modules/assistant/chatRunTypes'

export default defineNuxtPlugin({
  name: 'assistant',
  dependsOn: ['core', 'database', 'database-store', 'client-handler'],
  setup(nuxtApp) {
    const { $store, $registry } = nuxtApp
    const context = { app: nuxtApp }

    if (!$store.hasModule('assistant')) {
      $store.registerModuleNuxtSafe('assistant', assistantStore)
    }
    $registry.register('plugin', new AssistantPlugin(context))
    $registry.register('chatRunType', new AssistantChatRunType(context))
  },
})
