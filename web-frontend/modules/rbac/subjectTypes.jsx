import Avatar from '@baserow/modules/core/components/Avatar'
import { SubjectType } from '@baserow/modules/core/subjectTypes'
import TeamService from '@baserow/modules/rbac/services/team'

export const TEAM_SUBJECT_TYPE = 'baserow_enterprise.Team'

export class TeamSubjectType extends SubjectType {
  static getType() {
    return TEAM_SUBJECT_TYPE
  }

  getOrder() {
    return 20
  }

  get avatarComponent() {
    return (this._avatarComponent ??= ({ subject, size }) => (
      <Avatar
        initials=""
        color="yellow"
        icon="baserow-icon-team"
        rounded
        size={size}
      />
    ))
  }

  get iconClass() {
    return 'baserow-icon-team'
  }

  // A team passes its role on to its members instead of holding it itself.
  get holdsRolesDirectly() {
    return false
  }

  getTypeDisplayName() {
    return this.$t('subjectType.team')
  }

  getPluralTypeDisplayName() {
    return this.$t('subjectType.teams')
  }

  getSubtitle(subject) {
    return this.$t('subjectType.teamMembers', {
      count: subject.subject_count ?? 0,
    })
  }

  isEnabled(workspace) {
    return this.app.$hasPermission(
      'enterprise.teams.list_teams',
      workspace,
      workspace.id
    )
  }

  async fetchAssignableSubjects(workspace) {
    const { data } = await TeamService(this.app.$client).fetchAll(workspace.id)
    return data
  }
}
