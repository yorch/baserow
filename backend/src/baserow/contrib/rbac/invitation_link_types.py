from typing import Any, Dict, List, Optional

from baserow.core.models import Application, WorkspaceInvitationLink
from baserow.core.registries import InvitationLinkScopeType
from baserow.core.types import PermissionCheck

from .constants import (
    NO_ACCESS_ROLE_UID,
    NO_ROLE_LOW_PRIORITY_ROLE_UID,
)
from .handler import RoleAssignmentHandler
from .models import Team, TeamSubject
from .operations import CreateTeamSubjectOperationType
from .resolution import get_context_chain, get_role_with_fallback, load_workspace_roles


class RoleInvitationLinkScopeType(InvitationLinkScopeType):
    """
    A link that gives a role on an application, a table or a view. People that join
    through it become members of the workspace without a role of their own, so the
    role of the link is all they get.
    """

    def __init__(self, scope_type_name: str):
        self.type = scope_type_name

    def _handler(self) -> RoleAssignmentHandler:
        return RoleAssignmentHandler()

    def is_usable(self, invitation_link: WorkspaceInvitationLink) -> bool:
        scope = invitation_link.scope
        if scope is None:
            return False
        handler = self._handler()
        return handler.is_scope_supported_for_invitations(
            scope
        ) and not handler.is_scope_trashed(scope)

    def get_newcomer_permissions(self, invitation_link) -> str:
        return NO_ROLE_LOW_PRIORITY_ROLE_UID

    def get_raised_role(self, user, invitation_link) -> Optional[str]:
        handler = self._handler()
        scope = invitation_link.scope
        if scope is None:
            return None
        link_role = handler.get_role_by_uid(invitation_link.permissions, True)
        workspace_roles = load_workspace_roles(user, [invitation_link.workspace_id])[
            invitation_link.workspace_id
        ]
        chain = get_context_chain(scope)
        entry = next(
            (workspace_roles.entries[k] for k in chain if k in workspace_roles.entries),
            None,
        )
        current_roles = entry.roles if entry else []
        current_operations = entry.operations if entry else frozenset()
        if not link_role.operations > current_operations:
            return None
        if not current_roles:
            return NO_ACCESS_ROLE_UID
        best = max(current_roles, key=lambda r: (len(r.operations), r.id))
        return best.uid

    def give_role(self, user, invitation_link) -> None:
        handler = self._handler()
        scope = invitation_link.scope
        if scope is None:
            return
        role = get_role_with_fallback(invitation_link.permissions)
        handler.assign_role(user, invitation_link.workspace, role, scope)

    def get_manage_permission_checks(
        self, user, invitation_link
    ) -> List[PermissionCheck]:
        scope = invitation_link.scope
        if scope is None:
            return []
        return [
            PermissionCheck(
                user, self._handler().get_scope_operation_name(scope, "UPDATE"), scope
            )
        ]

    def get_scope_data(self, invitation_links) -> Dict[int, Dict[str, Any]]:
        data = {}
        for link in invitation_links:
            scope = link.scope
            if scope is None:
                continue
            entry = {"id": link.scope_id, "name": scope.name}
            if isinstance(scope, Application):
                entry["type"] = scope.get_type().type
            elif self.type == "database_view":
                entry["table_name"] = scope.table.name
            data[link.id] = entry
        return data


class TeamInvitationLinkScopeType(InvitationLinkScopeType):
    """A link that adds the people who open it to a team."""

    type = "team"

    def is_usable(self, invitation_link) -> bool:
        return Team.objects.filter(
            id=invitation_link.scope_id, workspace_id=invitation_link.workspace_id
        ).exists()

    def get_newcomer_permissions(self, invitation_link) -> str:
        return NO_ROLE_LOW_PRIORITY_ROLE_UID

    def get_raised_role(self, user, invitation_link) -> Optional[str]:
        return None

    def adds_member(self, user, invitation_link) -> bool:
        return not TeamSubject.objects_and_trash.filter(
            team_id=invitation_link.scope_id, subject_id=user.id
        ).exists()

    def give_role(self, user, invitation_link) -> None:
        from .teams import TeamHandler

        team = Team.objects.filter(id=invitation_link.scope_id).first()
        if team is None or not self.adds_member(user, invitation_link):
            return
        team_subject = TeamHandler()._add_member(team, user)
        from .signals import team_subject_created

        team_subject_created.send(self, team_subject=team_subject, user=None)

    def get_manage_permission_checks(
        self, user, invitation_link
    ) -> List[PermissionCheck]:
        from baserow.core.operations import CreateInvitationLinkWorkspaceOperationType

        team = invitation_link.scope
        if team is None:
            return []
        return [
            PermissionCheck(user, CreateTeamSubjectOperationType.type, team),
            PermissionCheck(
                user,
                CreateInvitationLinkWorkspaceOperationType.type,
                invitation_link.workspace,
            ),
        ]

    def get_scope_data(self, invitation_links) -> Dict[int, Dict[str, Any]]:
        from .teams import TeamHandler

        handler = TeamHandler()
        teams = (
            {
                t.id: t
                for t in handler.get_teams_queryset(
                    invitation_links[0].workspace if invitation_links else None
                )
            }
            if invitation_links
            else {}
        )
        data = {}
        for link in invitation_links:
            team = teams.get(link.scope_id)
            if team is None:
                continue
            data[link.id] = {
                "id": team.id,
                "name": team.name,
                "default_role": team.default_role_uid,
            }
        return data
