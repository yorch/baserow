"""
The actions of teams and roles. None of them can be undone: undoing would silently add
or remove access.
"""

import dataclasses
from typing import List, Optional

from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext_lazy as _

from rest_framework import serializers

from baserow.core.action.registries import (
    ActionScopeStr,
    ActionScopeType,
    ActionType,
    ActionTypeDescription,
)
from baserow.core.action.scopes import (
    WORKSPACE_ACTION_CONTEXT,
    WorkspaceActionScopeType,
)
from baserow.core.models import Workspace

from .handler import NewRoleAssignment, RoleAssignmentHandler
from .models import Team
from .scoped import ScopedInvitationHandler
from .teams import SubjectReference, TeamService


class TeamsActionScopeType(ActionScopeType):
    type = "teams_in_workspace"

    @classmethod
    def value(cls, workspace_id: int) -> ActionScopeStr:
        return WorkspaceActionScopeType.value(workspace_id) + cls.type

    def get_request_serializer_field(self) -> serializers.Field:
        return serializers.IntegerField(
            min_value=0,
            allow_null=True,
            required=False,
            help_text="If set to a workspace id, the actions on the teams of that "
            "workspace are included.",
        )

    def valid_serializer_value_to_scope_str(self, value: int):
        return self.value(value)


@dataclasses.dataclass
class TeamParams:
    team_id: int
    team_name: str
    workspace_id: int
    workspace_name: str


def _team_params(team: Team) -> TeamParams:
    return TeamParams(
        team_id=team.id,
        team_name=team.name,
        workspace_id=team.workspace_id,
        workspace_name=team.workspace.name,
    )


class TeamActionType(ActionType):
    """Base of the actions on teams, registered in the teams scope of the workspace."""

    @classmethod
    def scope(cls, workspace_id: int) -> ActionScopeStr:
        return TeamsActionScopeType.value(workspace_id)

    @classmethod
    def _register(cls, user, params, workspace: Workspace):
        cls.register_action(user, params, cls.scope(workspace.id), workspace=workspace)


class CreateTeamActionType(TeamActionType):
    type = "create_team"
    description = ActionTypeDescription(
        _("Create team"),
        _('Team "%(team_name)s" (%(team_id)s) created'),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = TeamParams

    @classmethod
    def do(cls, user: AbstractUser, workspace: Workspace, name: str, **kwargs) -> Team:
        team = TeamService().create_team(user, workspace, name, **kwargs)
        cls._register(user, _team_params(team), workspace)
        return team


class UpdateTeamActionType(TeamActionType):
    type = "update_team"
    description = ActionTypeDescription(
        _("Update team"),
        _('Team "%(team_name)s" (%(team_id)s) updated'),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = TeamParams

    @classmethod
    def do(cls, user: AbstractUser, team_id: int, name: str, **kwargs) -> Team:
        team = TeamService().update_team(user, team_id, name, **kwargs)
        cls._register(user, _team_params(team), team.workspace)
        return team


class DeleteTeamActionType(TeamActionType):
    type = "delete_team"
    description = ActionTypeDescription(
        _("Delete team"),
        _('Team "%(team_name)s" (%(team_id)s) deleted'),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = TeamParams

    @classmethod
    def do(cls, user: AbstractUser, team_id: int) -> Team:
        team = TeamService().delete_team(user, team_id)
        cls._register(user, _team_params(team), team.workspace)
        return team


@dataclasses.dataclass
class TeamSubjectParams(TeamParams):
    subject_id: int
    subject_type: str


class CreateTeamSubjectActionType(TeamActionType):
    type = "create_team_subject"
    description = ActionTypeDescription(
        _("Add team member"),
        _("Subject %(subject_id)s added to team %(team_id)s"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = TeamSubjectParams

    @classmethod
    def do(cls, user, team_id: int, reference: SubjectReference):
        team_subject = TeamService().create_subject(user, team_id, reference)
        team = team_subject.team
        cls._register(
            user,
            TeamSubjectParams(
                **dataclasses.asdict(_team_params(team)),
                subject_id=team_subject.subject_id,
                subject_type="auth.User",
            ),
            team.workspace,
        )
        return team_subject


class DeleteTeamSubjectActionType(TeamActionType):
    type = "delete_team_subject"
    description = ActionTypeDescription(
        _("Remove team member"),
        _("Subject %(subject_id)s removed from team %(team_id)s"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = TeamSubjectParams

    @classmethod
    def do(cls, user, team_id: int, team_subject_id: int):
        service = TeamService()
        team_subject = service.get_subject(user, team_id, team_subject_id)
        team = team_subject.team
        subject_id = team_subject.subject_id
        service.delete_subject(user, team_id, team_subject_id)
        cls._register(
            user,
            TeamSubjectParams(
                **dataclasses.asdict(_team_params(team)),
                subject_id=subject_id,
                subject_type="auth.User",
            ),
            team.workspace,
        )


@dataclasses.dataclass
class TeamInvitationParams(TeamParams):
    email: str = ""
    invitation_link_id: Optional[int] = None


class CreateTeamInvitationActionType(TeamActionType):
    type = "create_team_invitation"
    description = ActionTypeDescription(
        _("Invite to team"),
        _("%(email)s invited to team %(team_id)s"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = TeamInvitationParams

    @classmethod
    def do(cls, user, team_id: int, email: str):
        team_invitation = TeamService().create_team_invitation(user, team_id, email)
        team = team_invitation.team
        cls._register(
            user,
            TeamInvitationParams(
                **dataclasses.asdict(_team_params(team)),
                email=team_invitation.invitation.email,
            ),
            team.workspace,
        )
        return team_invitation


class DeleteTeamInvitationActionType(TeamActionType):
    type = "delete_team_invitation"
    description = ActionTypeDescription(
        _("Revoke team invitation"),
        _("Invitation of %(email)s to team %(team_id)s revoked"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = TeamInvitationParams

    @classmethod
    def do(cls, user, team_id: int, team_invitation_id: int):
        service = TeamService()
        team = service.handler.get_team(team_id)
        email = service.handler.get_team_invitation(team_invitation_id).invitation.email
        service.delete_team_invitation(user, team_id, team_invitation_id)
        cls._register(
            user,
            TeamInvitationParams(**dataclasses.asdict(_team_params(team)), email=email),
            team.workspace,
        )


class CreateTeamInvitationLinkActionType(TeamActionType):
    type = "create_team_invitation_link"
    description = ActionTypeDescription(
        _("Create team invitation link"),
        _("Invitation link %(invitation_link_id)s created for team %(team_id)s"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = TeamInvitationParams

    @classmethod
    def do(cls, user, team_id: int, name: str = ""):
        link = TeamService().create_team_invitation_link(user, team_id, name)
        team = TeamService().handler.get_team(team_id)
        cls._register(
            user,
            TeamInvitationParams(
                **dataclasses.asdict(_team_params(team)), invitation_link_id=link.id
            ),
            team.workspace,
        )
        return link


class UpdateTeamInvitationLinkActionType(TeamActionType):
    type = "update_team_invitation_link"
    description = ActionTypeDescription(
        _("Update team invitation link"),
        _("Invitation link %(invitation_link_id)s of team %(team_id)s updated"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = TeamInvitationParams

    @classmethod
    def do(cls, user, team_id: int, link_id: int, **kwargs):
        link = TeamService().update_team_invitation_link(
            user, team_id, link_id, **kwargs
        )
        team = TeamService().handler.get_team(team_id)
        cls._register(
            user,
            TeamInvitationParams(
                **dataclasses.asdict(_team_params(team)), invitation_link_id=link.id
            ),
            team.workspace,
        )
        return link


class DeleteTeamInvitationLinkActionType(TeamActionType):
    type = "delete_team_invitation_link"
    description = ActionTypeDescription(
        _("Delete team invitation link"),
        _("Invitation link %(invitation_link_id)s of team %(team_id)s deleted"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = TeamInvitationParams

    @classmethod
    def do(cls, user, team_id: int, link_id: int):
        TeamService().delete_team_invitation_link(user, team_id, link_id)
        team = TeamService().handler.get_team(team_id)
        cls._register(
            user,
            TeamInvitationParams(
                **dataclasses.asdict(_team_params(team)), invitation_link_id=link_id
            ),
            team.workspace,
        )


# --------------------------------------------------------------------------------
# Roles


class RoleActionType(ActionType):
    @classmethod
    def scope(cls, workspace_id: int) -> ActionScopeStr:
        return WorkspaceActionScopeType.value(workspace_id)


@dataclasses.dataclass
class BatchAssignRoleParams:
    workspace_id: int
    workspace_name: str
    assignments: List[dict]
    role_uid: str = ""
    subject_type: str = ""
    scope_type: str = ""


class BatchAssignRoleActionType(RoleActionType):
    type = "batch_assign_role"
    description = ActionTypeDescription(
        _("Assign role"),
        _(
            "Role %(role_uid)s assigned to subject type %(subject_type)s on scope "
            "type %(scope_type)s"
        ),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = BatchAssignRoleParams

    @classmethod
    def do(
        cls,
        user: AbstractUser,
        workspace: Workspace,
        new_role_assignments: List[NewRoleAssignment],
    ):
        from .resolution import get_scope_key

        handler = RoleAssignmentHandler()
        previous = []
        for item in new_role_assignments:
            previous.append(
                handler.get_current_role_uid(item.subject, workspace, item.scope)
            )
        assignments = handler.assign_role_batch_for_user(
            user, workspace, new_role_assignments
        )
        records = [
            {
                "subject_id": item.subject.id,
                "subject_type": handler.get_subject_type_name(item.subject),
                "scope_id": item.scope.id,
                "scope_type": get_scope_key(item.scope)[0],
                "previous_role_uid": before,
                "new_role_uid": item.role.uid if item.role else None,
            }
            for item, before in zip(new_role_assignments, previous)
        ]
        params = BatchAssignRoleParams(
            workspace_id=workspace.id,
            workspace_name=workspace.name,
            assignments=records,
            role_uid=(records[0]["new_role_uid"] or "") if len(records) == 1 else "",
            subject_type=records[0]["subject_type"] if len(records) == 1 else "",
            scope_type=records[0]["scope_type"] if len(records) == 1 else "",
        )
        cls.register_action(user, params, cls.scope(workspace.id), workspace=workspace)
        return assignments


@dataclasses.dataclass
class ScopedInvitationParams:
    workspace_id: int
    workspace_name: str
    scope_id: int
    scope_type: str
    email: str = ""
    role_uid: str = ""
    invitation_link_id: Optional[int] = None


def _scoped_params(workspace, scope, **kwargs) -> ScopedInvitationParams:
    from .resolution import get_scope_key

    return ScopedInvitationParams(
        workspace_id=workspace.id,
        workspace_name=workspace.name,
        scope_id=scope.id,
        scope_type=get_scope_key(scope)[0],
        **kwargs,
    )


class CreateScopedInvitationActionType(RoleActionType):
    type = "create_scoped_invitation"
    description = ActionTypeDescription(
        _("Invite with role"),
        _("%(email)s invited with role %(role_uid)s on %(scope_type)s %(scope_id)s"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = ScopedInvitationParams

    @classmethod
    def do(cls, user, workspace, email, role, scope):
        invitation = ScopedInvitationHandler().create_scoped_invitation(
            user, workspace, email, role, scope
        )
        cls.register_action(
            user,
            _scoped_params(
                workspace, scope, email=invitation.invitation.email, role_uid=role.uid
            ),
            cls.scope(workspace.id),
            workspace=workspace,
        )
        return invitation


class UpdateScopedInvitationActionType(RoleActionType):
    type = "update_scoped_invitation"
    description = ActionTypeDescription(
        _("Update invitation role"),
        _("Invitation of %(email)s updated to role %(role_uid)s"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = ScopedInvitationParams

    @classmethod
    def do(cls, user, scoped_invitation, role):
        handler = ScopedInvitationHandler()
        workspace = scoped_invitation.invitation.workspace
        scope = scoped_invitation.scope
        handler.update_scoped_invitation(user, scoped_invitation, role)
        cls.register_action(
            user,
            _scoped_params(
                workspace,
                scope,
                email=scoped_invitation.invitation.email,
                role_uid=role.uid,
            ),
            cls.scope(workspace.id),
            workspace=workspace,
        )
        return scoped_invitation


class DeleteScopedInvitationActionType(RoleActionType):
    type = "delete_scoped_invitation"
    description = ActionTypeDescription(
        _("Revoke invitation role"),
        _("Role invitation of %(email)s revoked"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = ScopedInvitationParams

    @classmethod
    def do(cls, user, scoped_invitation):
        workspace = scoped_invitation.invitation.workspace
        scope = scoped_invitation.scope
        email = scoped_invitation.invitation.email
        ScopedInvitationHandler().delete_scoped_invitation(user, scoped_invitation)
        cls.register_action(
            user,
            _scoped_params(workspace, scope, email=email),
            cls.scope(workspace.id),
            workspace=workspace,
        )


class CreateScopedInvitationLinkActionType(RoleActionType):
    type = "create_scoped_invitation_link"
    description = ActionTypeDescription(
        _("Create invitation link with role"),
        _("Invitation link %(invitation_link_id)s created with role %(role_uid)s"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = ScopedInvitationParams

    @classmethod
    def do(cls, user, workspace, scope, role, name=""):
        link = ScopedInvitationHandler().create_scoped_invitation_link(
            user, workspace, scope, role, name
        )
        cls.register_action(
            user,
            _scoped_params(
                workspace, scope, role_uid=role.uid, invitation_link_id=link.id
            ),
            cls.scope(workspace.id),
            workspace=workspace,
        )
        return link


class UpdateScopedInvitationLinkActionType(RoleActionType):
    type = "update_scoped_invitation_link"
    description = ActionTypeDescription(
        _("Update invitation link with role"),
        _("Invitation link %(invitation_link_id)s updated"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = ScopedInvitationParams

    @classmethod
    def do(cls, user, link, role=None, name=None, password=None):
        ScopedInvitationHandler().update_scoped_invitation_link(
            user, link, role=role, name=name, password=password
        )
        cls.register_action(
            user,
            _scoped_params(
                link.workspace,
                link.scope,
                role_uid=link.permissions,
                invitation_link_id=link.id,
            ),
            cls.scope(link.workspace_id),
            workspace=link.workspace,
        )
        return link


class DeleteScopedInvitationLinkActionType(RoleActionType):
    type = "delete_scoped_invitation_link"
    description = ActionTypeDescription(
        _("Delete invitation link with role"),
        _("Invitation link %(invitation_link_id)s deleted"),
        WORKSPACE_ACTION_CONTEXT,
    )
    Params = ScopedInvitationParams

    @classmethod
    def do(cls, user, link):
        workspace = link.workspace
        scope = link.scope
        link_id = link.id
        ScopedInvitationHandler().delete_scoped_invitation_link(user, link)
        cls.register_action(
            user,
            _scoped_params(workspace, scope, invitation_link_id=link_id),
            cls.scope(workspace.id),
            workspace=workspace,
        )


TEAM_ACTION_TYPES = [
    CreateTeamActionType,
    UpdateTeamActionType,
    DeleteTeamActionType,
    CreateTeamSubjectActionType,
    DeleteTeamSubjectActionType,
    CreateTeamInvitationActionType,
    DeleteTeamInvitationActionType,
    CreateTeamInvitationLinkActionType,
    UpdateTeamInvitationLinkActionType,
    DeleteTeamInvitationLinkActionType,
]

ROLE_ACTION_TYPES = [
    BatchAssignRoleActionType,
    CreateScopedInvitationActionType,
    UpdateScopedInvitationActionType,
    DeleteScopedInvitationActionType,
    CreateScopedInvitationLinkActionType,
    UpdateScopedInvitationLinkActionType,
    DeleteScopedInvitationLinkActionType,
]
