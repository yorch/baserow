import { markRaw } from 'vue'
import { AgentChannelType } from '@baserow/modules/agent/agentChannelTypes'
import AgentPublicChatForm from '@baserow/modules/agents/components/AgentPublicChatForm'
import AgentWebsiteWidgetForm from '@baserow/modules/agents/components/AgentWebsiteWidgetForm'
import { getEmbedCode } from '@baserow/modules/agents/utils/channels'

const PublicChatForm = markRaw(AgentPublicChatForm)
const WebsiteWidgetForm = markRaw(AgentWebsiteWidgetForm)

export class PublicChatAgentChannelType extends AgentChannelType {
  static getType() {
    return 'public_chat'
  }

  get name() {
    return this.$t('agentChannels.publicChat')
  }

  get description() {
    return this.$t('agentChannels.publicChatDescription')
  }

  get icon() {
    return 'iconoir-multi-bubble'
  }

  get formComponent() {
    return PublicChatForm
  }

  getFormProps({ savePassword }) {
    return { savePassword }
  }

  getChannelName(channel) {
    return channel.title || this.name
  }

  getOrder() {
    return 10
  }
}

export class WebsiteWidgetAgentChannelType extends AgentChannelType {
  static getType() {
    return 'website_widget'
  }

  get name() {
    return this.$t('agentChannels.websiteWidget')
  }

  get description() {
    return this.$t('agentChannels.websiteWidgetDescription')
  }

  get icon() {
    return 'iconoir-code-brackets'
  }

  get formComponent() {
    return WebsiteWidgetForm
  }

  getChannelName(channel) {
    return channel.title || this.name
  }

  /** @returns {string} The snippet that puts the widget of the channel on a site. */
  getEmbedCode(channel) {
    return getEmbedCode(this.app.$config.public.publicBackendUrl, channel.slug)
  }

  getOrder() {
    return 20
  }
}
