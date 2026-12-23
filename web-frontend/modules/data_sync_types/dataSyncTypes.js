import {
  DataSyncType,
  PostgreSQLDataSyncType,
} from '@baserow/modules/database/dataSyncTypes'
import LocalBaserowTableDataSync from '@baserow/modules/data_sync_types/components/dataSync/LocalBaserowTableDataSync'
import JiraIssuesDataSync from '@baserow/modules/data_sync_types/components/dataSync/JiraIssuesDataSync'
import GitHubIssuesDataSync from '@baserow/modules/data_sync_types/components/dataSync/GitHubIssuesDataSync'
import GitLabIssuesDataSync from '@baserow/modules/data_sync_types/components/dataSync/GitLabIssuesDataSync'
import HubSpotContactsDataSync from '@baserow/modules/data_sync_types/components/dataSync/HubSpotContactsDataSync'

export class LocalBaserowTableDataSyncType extends DataSyncType {
  static getType() {
    return 'local_baserow_table'
  }

  getIconClass() {
    return 'iconoir-table'
  }

  getName() {
    return this.app.$i18n.t('dataSyncType.localBaserowTable')
  }

  getFormComponent() {
    return LocalBaserowTableDataSync
  }
}

export class JiraIssuesDataSyncType extends DataSyncType {
  static getType() {
    return 'jira_issues'
  }

  getIconClass() {
    return 'baserow-icon-jira'
  }

  getName() {
    return this.app.$i18n.t('dataSyncType.jiraIssues')
  }

  getFormComponent() {
    return JiraIssuesDataSync
  }

  getExtendingSyncCredential() {
    const { $i18n: i18n } = this.app
    return {
      name: 'jira_api_token',
      label: i18n.t('jiraIssuesDataSync.token'),
    }
  }
}

export class GitHubIssuesDataSyncType extends DataSyncType {
  static getType() {
    return 'github_issues'
  }

  getIconClass() {
    return 'iconoir-github'
  }

  getName() {
    return this.app.$i18n.t('dataSyncType.githubIssues')
  }

  getFormComponent() {
    return GitHubIssuesDataSync
  }

  getExtendingSyncCredential() {
    const { $i18n: i18n } = this.app
    return {
      name: 'github_issues_api_token',
      label: i18n.t('githubIssuesDataSync.token'),
    }
  }
}

export class GitLabIssuesDataSyncType extends DataSyncType {
  static getType() {
    return 'gitlab_issues'
  }

  getIconClass() {
    return 'baserow-icon-gitlab'
  }

  getName() {
    return this.app.$i18n.t('dataSyncType.gitlabIssues')
  }

  getFormComponent() {
    return GitLabIssuesDataSync
  }

  getExtendingSyncCredential() {
    const { $i18n: i18n } = this.app
    return {
      name: 'gitlab_access_token',
      label: i18n.t('gitlabIssuesDataSync.token'),
    }
  }
}

export class HubSpotContactsDataSyncType extends DataSyncType {
  static getType() {
    return 'hubspot_contacts'
  }

  getIconClass() {
    return 'baserow-icon-hubspot'
  }

  getName() {
    return this.app.$i18n.t('dataSyncType.hubspotContacts')
  }

  getFormComponent() {
    return HubSpotContactsDataSync
  }

  getExtendingSyncCredential() {
    const { $i18n: i18n } = this.app
    return {
      name: 'hubspot_access_token',
      label: i18n.t('hubspotContactsDataSync.token'),
    }
  }
}

export class RealtimePushPostgreSQLDataSyncType extends PostgreSQLDataSyncType {
  getTwoWayDataSyncStrategy() {
    return 'realtime_push'
  }
}
