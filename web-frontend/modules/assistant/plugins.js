import { BaserowPlugin } from '@baserow/modules/core/plugins'
import AssistantSidebarItem from '@baserow/modules/assistant/components/AssistantSidebarItem'
import AssistantPanel from '@baserow/modules/assistant/components/AssistantPanel'
import { assistantIsUsable } from '@baserow/modules/assistant/utils/assistant'

export class AssistantPlugin extends BaserowPlugin {
  static getType() {
    return 'assistant'
  }

  getSidebarWorkspaceComponents(workspace) {
    return assistantIsUsable(this.app, workspace)
      ? [AssistantSidebarItem]
      : []
  }

  getRightSidebarWorkspaceComponents(workspace) {
    return assistantIsUsable(this.app, workspace) ? [AssistantPanel] : []
  }
}
