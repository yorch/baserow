from collections import defaultdict
from typing import Dict, List

from django.contrib.auth.models import AbstractUser
from django.contrib.contenttypes.models import ContentType

from rest_framework import serializers

from baserow.api.user.registries import MemberDataType
from baserow.api.workspaces.invitations.registries import InvitationDataType
from baserow.core.handler import CoreHandler
from baserow.core.models import User, Workspace, WorkspaceUser
from baserow.core.operations import (
    ListWorkspaceUsersWorkspaceOperationType,
)

from ..constants import NO_ROLE_LOW_PRIORITY_ROLE_UID
from ..handler import RoleAssignmentHandler
from ..models import (
    TeamSubject,
    WorkspaceTeamInvitation,
)
from ..operations import ReadTeamOperationType
from ..roles import role_cache


class TeamReferenceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class TeamsMemberDataType(MemberDataType):
    """Adds the teams each member belongs to."""

    type = "teams"

    def get_request_serializer_field(self):
        return TeamReferenceSerializer(many=True, read_only=True, required=False)

    def annotate_serialized_workspace_members_data(
        self, workspace: Workspace, serialized_data, user: AbstractUser
    ):
        user_ids = [row["user_id"] for row in serialized_data]
        teams_per_user = defaultdict(list)
        memberships = TeamSubject.objects.filter(
            team__workspace=workspace,
            team__trashed=False,
            subject_type=ContentType.objects.get_for_model(User),
            subject_id__in=user_ids,
        ).select_related("team")
        for membership in memberships:
            teams_per_user[membership.subject_id].append(
                {"id": membership.team_id, "name": membership.team.name}
            )
        for row in serialized_data:
            row["teams"] = sorted(
                teams_per_user.get(row["user_id"], []),
                key=lambda t: (t["name"], t["id"]),
            )
        return serialized_data


class RoleMemberDataType(MemberDataType):
    """Adds the resolved and the highest role of each member."""

    type = "role"

    def get_request_serializer_field(self):
        return {
            "highest_role_uid": serializers.CharField(
                read_only=True,
                required=False,
                help_text="The highest role the member has anywhere in the workspace.",
            )
        }

    def annotate_serialized_workspace_members_data(
        self, workspace: Workspace, serialized_data, user: AbstractUser
    ):
        if not CoreHandler().check_permissions(
            user,
            ListWorkspaceUsersWorkspaceOperationType.type,
            workspace=workspace,
            context=workspace,
            raise_permission_exceptions=False,
        ):
            return serialized_data

        members = list(
            User.objects_and_identities.filter(
                id__in=[row["user_id"] for row in serialized_data]
            )
        )
        highest = RoleAssignmentHandler().get_highest_role_per_user(workspace, members)
        for row in serialized_data:
            row["highest_role_uid"] = highest.get(row["user_id"])
        return serialized_data

    def annotate_serialized_admin_users_data(
        self, user_ids: List[int], serialized_data, user: AbstractUser
    ):
        best: Dict[int, str] = {}
        counts: Dict[int, int] = {}
        for user_id, permissions in WorkspaceUser.objects.filter(
            user_id__in=user_ids
        ).values_list("user_id", "permissions"):
            role = role_cache.by_uid(
                "BUILDER" if permissions == "MEMBER" else permissions
            )
            if role is None:
                continue
            if len(role.operations) >= counts.get(user_id, -1):
                counts[user_id] = len(role.operations)
                best[user_id] = role.uid
        for row in serialized_data:
            row["highest_role_uid"] = best.get(row["id"])
        return serialized_data


class RoleAssignmentCountMemberDataType(MemberDataType):
    """Adds the number of roles each member has on applications, tables and views."""

    type = "role_assignment_count"

    def get_request_serializer_field(self):
        return serializers.IntegerField(read_only=True, required=False)

    def annotate_serialized_workspace_members_data(
        self, workspace: Workspace, serialized_data, user: AbstractUser
    ):
        if not CoreHandler().check_permissions(
            user,
            ListWorkspaceUsersWorkspaceOperationType.type,
            workspace=workspace,
            context=workspace,
            raise_permission_exceptions=False,
        ):
            return serialized_data
        members = list(
            User.objects_and_identities.filter(
                id__in=[row["user_id"] for row in serialized_data]
            )
        )
        counts = RoleAssignmentHandler().count_subject_role_assignments(
            user, workspace, members
        )
        for row in serialized_data:
            row["role_assignment_count"] = counts.get(("User", row["user_id"]), 0)
        return serialized_data


class TeamWorkspaceRoleMemberDataType(MemberDataType):
    """
    Adds the workspace role members without a role of their own get through their
    teams, with the teams that give it.
    """

    type = "team_workspace_role"

    def get_request_serializer_field(self):
        return serializers.DictField(read_only=True, required=False, allow_null=True)

    def annotate_serialized_workspace_members_data(
        self, workspace: Workspace, serialized_data, user: AbstractUser
    ):
        from ..operations import ReadRoleWorkspaceOperationType

        for row in serialized_data:
            row["team_workspace_role"] = None
        if not CoreHandler().check_permissions(
            user,
            ReadRoleWorkspaceOperationType.type,
            workspace=workspace,
            context=workspace,
            raise_permission_exceptions=False,
        ):
            return serialized_data

        fallback_rows = [
            row
            for row in serialized_data
            if row["permissions"] == NO_ROLE_LOW_PRIORITY_ROLE_UID
        ]
        if not fallback_rows:
            return serialized_data

        handler = RoleAssignmentHandler()
        members = {
            m.id: m
            for m in User.objects_and_identities.filter(
                id__in=[row["user_id"] for row in fallback_rows]
            )
        }
        accesses = handler.get_effective_access(
            workspace, workspace, list(members.values())
        )
        visible = handler.get_visible_effective_access_team_ids(
            user, workspace, accesses
        )
        access_per_user = {access.subject.id: access for access in accesses}
        for row in fallback_rows:
            access = access_per_user.get(row["user_id"])
            if access is None:
                continue
            row["team_workspace_role"] = {
                "role_uid": access.role.uid,
                "teams": [
                    {"id": team.id, "name": team.name}
                    for team in access.teams
                    if team.id in visible
                ],
            }
        return serialized_data


class ScopesInvitationDataType(InvitationDataType):
    """Adds the roles on applications, tables and views an invitation carries."""

    type = "scopes"

    def get_serializer_field(self):
        return serializers.ListField(child=serializers.DictField(), read_only=True)

    def annotate_serialized_workspace_invitations_data(
        self, workspace, serialized_data, user
    ):
        from ..scoped import ScopedInvitationHandler

        scoped = ScopedInvitationHandler().get_readable_scoped_invitations(
            user, workspace, [row["id"] for row in serialized_data]
        )
        per_invitation = defaultdict(list)
        for item in scoped:
            scope = item.scope
            per_invitation[item.invitation_id].append(
                {
                    "scope_type": RoleAssignmentHandler().get_scope_type_name(scope),
                    "scope_id": item.scope_id,
                    "name": scope.name,
                    "role": item.role.uid,
                }
            )
        for row in serialized_data:
            row["scopes"] = per_invitation.get(row["id"], [])
        return serialized_data


class TeamsInvitationDataType(InvitationDataType):
    """Adds the teams an invitation adds the invited person to."""

    type = "teams"

    def get_serializer_field(self):
        return TeamReferenceSerializer(many=True, read_only=True)

    def annotate_serialized_workspace_invitations_data(
        self, workspace, serialized_data, user
    ):
        from baserow.core.types import PermissionCheck

        links = list(
            WorkspaceTeamInvitation.objects.filter(
                invitation_id__in=[row["id"] for row in serialized_data],
                team__trashed=False,
            ).select_related("team")
        )
        checks = {
            link.team_id: PermissionCheck(user, ReadTeamOperationType.type, link.team)
            for link in links
        }
        results = CoreHandler().check_multiple_permissions(
            list(checks.values()), workspace=workspace
        )
        per_invitation = defaultdict(list)
        for link in links:
            if results.get(checks[link.team_id]) is True:
                per_invitation[link.invitation_id].append(
                    {"id": link.team_id, "name": link.team.name}
                )
        for row in serialized_data:
            row["teams"] = per_invitation.get(row["id"], [])
        return serialized_data
