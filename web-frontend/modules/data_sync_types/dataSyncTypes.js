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
}

export class RealtimePushPostgreSQLDataSyncType extends PostgreSQLDataSyncType {
  getTwoWayDataSyncStrategy() {
    return 'realtime_push'
  }
}
