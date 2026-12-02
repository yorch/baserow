import { WorkspaceSettingsPageType } from '@baserow/modules/core/workspaceSettingsPageTypes'

export class TeamsWorkspaceSettingsPageType extends WorkspaceSettingsPageType {
  static getType() {
    return 'teams'
  }

  getOrder() {
    return 30
  }

  getName() {
    return this.app.$i18n.t('teamsSettings.teamsTabTitle')
  }

  hasPermission(workspace) {
    return this.app.$hasPermission(
      'enterprise.teams.list_teams',
      workspace,
      workspace.id
    )
  }

  getRoute(workspace) {
    return {
      name: 'settings-teams',
      params: { workspaceId: workspace.id },
    }
  }
}
