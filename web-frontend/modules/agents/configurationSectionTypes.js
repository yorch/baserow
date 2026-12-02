import { markRaw } from 'vue'
import { AgentConfigurationSectionType } from '@baserow/modules/agent/configurationSectionTypes'
import { CONFIGURATION_SECTION_GROUP } from '@baserow/modules/agent/constants'
import AgentChannelsSection from '@baserow/modules/agents/components/AgentChannelsSection'
import AgentPermissionsSection from '@baserow/modules/agents/components/AgentPermissionsSection'

const ChannelsSection = markRaw(AgentChannelsSection)
const PermissionsSection = markRaw(AgentPermissionsSection)

export class ChannelsAgentConfigurationSectionType extends AgentConfigurationSectionType {
  static getType() {
    return 'channels'
  }

  get name() {
    return this.$t('agentChannels.title')
  }

  get description() {
    return this.$t('agentChannels.description')
  }

  get icon() {
    return 'iconoir-multi-bubble'
  }

  get component() {
    return ChannelsSection
  }

  get group() {
    return CONFIGURATION_SECTION_GROUP.START
  }

  getOrder() {
    return 25
  }
}

export class PermissionsAgentConfigurationSectionType extends AgentConfigurationSectionType {
  static getType() {
    return 'permissions'
  }

  get name() {
    return this.$t('agentPermissions.title')
  }

  get description() {
    return this.$t('agentPermissions.description')
  }

  get icon() {
    return 'iconoir-group'
  }

  get component() {
    return PermissionsSection
  }

  get group() {
    return CONFIGURATION_SECTION_GROUP.START
  }

  getOrder() {
    return 32
  }
}
