import {
  PublicChatAgentChannelType,
  WebsiteWidgetAgentChannelType,
} from '@baserow/modules/agents/agentChannelTypes'
import {
  ChannelsAgentConfigurationSectionType,
  PermissionsAgentConfigurationSectionType,
} from '@baserow/modules/agents/configurationSectionTypes'

export default defineNuxtPlugin({
  name: 'agents',
  dependsOn: ['core', 'agent'],
  setup(nuxtApp) {
    const context = { app: nuxtApp }

    nuxtApp.$registry.register(
      'agentChannelType',
      new PublicChatAgentChannelType(context)
    )
    nuxtApp.$registry.register(
      'agentChannelType',
      new WebsiteWidgetAgentChannelType(context)
    )
    nuxtApp.$registry.register(
      'agentConfigurationSection',
      new ChannelsAgentConfigurationSectionType(context)
    )
    nuxtApp.$registry.register(
      'agentConfigurationSection',
      new PermissionsAgentConfigurationSectionType(context)
    )
  },
})
