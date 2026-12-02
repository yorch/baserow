import { BaserowPlugin } from '@baserow/modules/core/plugins'
import AutomaticSnapshotScheduleSection from '@baserow/modules/workspace_automation/components/snapshots/AutomaticSnapshotScheduleSection'
import AutomaticSnapshotsSettings from '@baserow/modules/workspace_automation/components/snapshots/AutomaticSnapshotsSettings'

export class WorkspaceAutomationPlugin extends BaserowPlugin {
  static getType() {
    return 'workspace_automation'
  }

  getSnapshotModalComponents(workspace, application) {
    return [AutomaticSnapshotScheduleSection]
  }

  getWorkspaceSnapshotSettingsComponents(workspace) {
    return [AutomaticSnapshotsSettings]
  }
}
