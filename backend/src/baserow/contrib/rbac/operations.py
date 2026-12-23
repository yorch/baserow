from abc import ABC

from baserow.contrib.database.table.operations import DatabaseTableOperationType
from baserow.contrib.database.views.operations import ViewOperationType
from baserow.core.operations import (
    ApplicationOperationType,
    WorkspaceCoreOperationType,
)
from baserow.core.registries import OperationType


class AssignRoleWorkspaceOperationType(WorkspaceCoreOperationType):
    type = "workspace.assign_role"


class ReadRoleWorkspaceOperationType(WorkspaceCoreOperationType):
    type = "workspace.read_role"


class ReadRoleApplicationOperationType(ApplicationOperationType):
    type = "application.read_role"


class UpdateRoleApplicationOperationType(ApplicationOperationType):
    type = "application.update_role"


class ReadRoleTableOperationType(DatabaseTableOperationType):
    type = "database.table.read_role"


class UpdateRoleTableOperationType(DatabaseTableOperationType):
    type = "database.table.update_role"


class ReadRoleViewOperationType(ViewOperationType):
    type = "database.table.view.read_role"


class UpdateRoleViewOperationType(ViewOperationType):
    type = "database.table.view.update_role"


class ListenToAllRestrictedViewEventsOperationType(ViewOperationType):
    type = "database.table.view.listen_to_all_restricted_view"


class TeamsWorkspaceOperationType(OperationType, ABC):
    context_scope_name = "workspace"


class TeamOperationType(OperationType, ABC):
    context_scope_name = "team"


class TeamSubjectOperationType(OperationType, ABC):
    context_scope_name = "team_subject"


class CreateTeamOperationType(TeamsWorkspaceOperationType):
    type = "enterprise.teams.create_team"


class ListTeamsOperationType(TeamsWorkspaceOperationType):
    type = "enterprise.teams.list_teams"
    object_scope_name = "team"


class ReadTeamOperationType(TeamOperationType):
    type = "enterprise.teams.team.read"


class UpdateTeamOperationType(TeamOperationType):
    type = "enterprise.teams.team.update"


class DeleteTeamOperationType(TeamOperationType):
    type = "enterprise.teams.team.delete"


class RestoreTeamOperationType(TeamOperationType):
    type = "enterprise.teams.team.restore"


class CreateTeamSubjectOperationType(TeamOperationType):
    type = "enterprise.teams.create_subject"


class ListTeamSubjectsOperationType(TeamOperationType):
    type = "enterprise.teams.list_subjects"
    object_scope_name = "team_subject"


class ReadTeamSubjectOperationType(TeamSubjectOperationType):
    type = "enterprise.teams.read_subject"


class DeleteTeamSubjectOperationType(TeamSubjectOperationType):
    type = "enterprise.teams.delete_subject"


ROLE_OPERATION_TYPES = [
    AssignRoleWorkspaceOperationType,
    ReadRoleWorkspaceOperationType,
    ReadRoleApplicationOperationType,
    UpdateRoleApplicationOperationType,
    ReadRoleTableOperationType,
    UpdateRoleTableOperationType,
    ReadRoleViewOperationType,
    UpdateRoleViewOperationType,
    ListenToAllRestrictedViewEventsOperationType,
]

TEAM_OPERATION_TYPES = [
    CreateTeamOperationType,
    ListTeamsOperationType,
    ReadTeamOperationType,
    UpdateTeamOperationType,
    DeleteTeamOperationType,
    RestoreTeamOperationType,
    CreateTeamSubjectOperationType,
    ListTeamSubjectsOperationType,
    ReadTeamSubjectOperationType,
    DeleteTeamSubjectOperationType,
]
