"""
Teams: groups of people that are given roles together. `TeamHandler` holds the domain
logic without permission checks, `TeamService` checks the permissions of the user first.
"""

import dataclasses
from typing import Iterable, List, Optional

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError, transaction
from django.db.models import Count, OuterRef, QuerySet, Subquery

from baserow.core.exceptions import WorkspaceInvitationLinkSignupsDisabled
from baserow.core.handler import CoreHandler
from baserow.core.models import (
    Workspace,
    WorkspaceInvitation,
    WorkspaceInvitationLink,
)
from baserow.core.registries import subject_type_registry
from baserow.core.trash.handler import TrashHandler

from .constants import (
    NO_ACCESS_ROLE_UID,
    NO_ROLE_LOW_PRIORITY_ROLE_UID,
    TEAM_MEMBER_SUBJECT_TYPES,
    USER_SUBJECT_TYPE,
)
from .exceptions import (
    RoleNotExist,
    SubjectBadRequest,
    SubjectNotExist,
    SubjectNotInWorkspace,
    SubjectUnsupported,
    TeamDoesNotExist,
    TeamInvitationDoesNotExist,
    TeamNameNotUnique,
    TeamSubjectBulkDoesNotExist,
    TeamSubjectDoesNotExist,
)
from .handler import RoleAssignmentHandler
from .models import (
    RoleAssignment,
    Team,
    TeamSubject,
    WorkspaceTeamInvitation,
)
from .operations import (
    CreateTeamOperationType,
    CreateTeamSubjectOperationType,
    DeleteTeamOperationType,
    DeleteTeamSubjectOperationType,
    ListTeamsOperationType,
    ListTeamSubjectsOperationType,
    ReadTeamOperationType,
    ReadTeamSubjectOperationType,
    UpdateTeamOperationType,
)
from .signals import (
    team_created,
    team_deleted,
    team_subject_created,
    team_subject_deleted,
    team_updated,
)

User = get_user_model()

# Marks a default role that wasn't given, which isn't the same as having none.
DEFAULT_ROLE_NOT_GIVEN = object()


@dataclasses.dataclass
class SubjectReference:
    """Names a person to add to a team, by id or by email address."""

    subject_type: str = USER_SUBJECT_TYPE
    subject_id: Optional[int] = None
    subject_user_email: Optional[str] = None


class TeamHandler:
    # ----------------------------------------------------------------------------
    # Teams

    def get_team(self, team_id: int, base_queryset: Optional[QuerySet] = None) -> Team:
        queryset = base_queryset if base_queryset is not None else Team.objects.all()
        try:
            return queryset.select_related("workspace").get(id=team_id)
        except Team.DoesNotExist as exc:
            raise TeamDoesNotExist(f"The team {team_id} does not exist.") from exc

    def get_team_for_update(self, team_id: int) -> Team:
        return self.get_team(team_id, Team.objects.select_for_update(of=("self",)))

    def get_teams_queryset(
        self,
        workspace: Workspace,
        search: Optional[str] = None,
        sorts: Optional[List[str]] = None,
        base_queryset: Optional[QuerySet] = None,
    ) -> QuerySet:
        """
        The teams of the workspace with the number of members and the uid of the
        default role annotated.
        """

        default_role = RoleAssignment.objects.filter(
            workspace=workspace,
            subject_type=ContentType.objects.get_for_model(Team),
            subject_id=OuterRef("id"),
            scope_type=ContentType.objects.get_for_model(Workspace),
            scope_id=workspace.id,
        ).values("role__uid")[:1]

        queryset = (
            base_queryset if base_queryset is not None else Team.objects.all()
        ).filter(workspace=workspace)
        queryset = queryset.annotate(
            _annotated_default_role_uid=Subquery(default_role),
            annotated_subject_count=Count("subjects", distinct=True),
        )
        if search:
            queryset = queryset.filter(name__icontains=search)
        order_by = []
        for sort in sorts or []:
            descending = sort.startswith("-")
            field = sort.lstrip("-")
            if field == "name":
                order_by.append(("-" if descending else "") + "name")
            elif field == "subjects":
                order_by.append(("-" if descending else "") + "annotated_subject_count")
        return queryset.order_by(*order_by, "name", "id")

    def create_team(
        self,
        user,
        workspace: Workspace,
        name: str,
        default_role_uid=NO_ACCESS_ROLE_UID,
        subjects: Optional[List[SubjectReference]] = None,
    ) -> Team:
        """
        :param default_role_uid: The workspace role of the team, `None` to give none.
        :raises TeamNameNotUnique: If the workspace has a team with the name.
        """

        role = self._get_default_role(default_role_uid, workspace)
        with transaction.atomic():
            try:
                with transaction.atomic():
                    team = Team.objects.create(name=name, workspace=workspace)
            except IntegrityError as exc:
                raise TeamNameNotUnique(name) from exc

            if subjects:
                self.bulk_create_subjects(user, team, subjects)
            RoleAssignmentHandler().assign_role(team, workspace, role, workspace)

        team_created.send(self, team=team, user=user)
        return team

    def update_team(
        self,
        user,
        team: Team,
        name: str,
        default_role_uid=NO_ACCESS_ROLE_UID,
        subjects: Optional[List[SubjectReference]] = None,
    ) -> Team:
        """
        :param subjects: The new members. None keeps the members, otherwise the
            members become exactly these.
        """

        workspace = team.workspace
        role = self._get_default_role(default_role_uid, workspace)
        with transaction.atomic():
            team.name = name
            try:
                with transaction.atomic():
                    team.save(update_fields=["name", "updated_on"])
            except IntegrityError as exc:
                raise TeamNameNotUnique(name) from exc

            if subjects is not None:
                self._replace_subjects(user, team, subjects)
            RoleAssignmentHandler().assign_role(team, workspace, role, workspace)

        team_updated.send(self, team=team, user=user)
        return team

    def delete_team(self, user, team: Team) -> None:
        TrashHandler.trash(user, team.workspace, None, team)
        team_deleted.send(self, team=team, user=user)

    def _get_default_role(self, role_uid, workspace: Workspace):
        if role_uid is None:
            return None
        role = RoleAssignmentHandler().get_assignable_role_by_uid(role_uid, workspace)
        if role.uid == NO_ROLE_LOW_PRIORITY_ROLE_UID:
            raise RoleNotExist("A team can't have the 'no role' role.")
        return role

    # ----------------------------------------------------------------------------
    # Members

    def get_subject(self, team_subject_id: int) -> TeamSubject:
        try:
            return TeamSubject.objects.select_related("team__workspace").get(
                id=team_subject_id
            )
        except TeamSubject.DoesNotExist as exc:
            raise TeamSubjectDoesNotExist() from exc

    def get_subjects_queryset(self, team: Team) -> QuerySet[TeamSubject]:
        return TeamSubject.objects.filter(team=team).select_related("team")

    def _find_user(self, workspace: Workspace, reference: SubjectReference):
        if reference.subject_type not in TEAM_MEMBER_SUBJECT_TYPES:
            raise SubjectUnsupported(reference.subject_type)
        subject_type = subject_type_registry.get(reference.subject_type)

        if reference.subject_id is not None:
            queryset = subject_type.get_queryset().filter(id=reference.subject_id)
        elif reference.subject_user_email:
            if not subject_type.supports_lookup_field("email"):
                raise SubjectBadRequest()
            queryset = User.objects.filter(email__iexact=reference.subject_user_email)
        else:
            raise SubjectBadRequest()

        user = queryset.first()
        if user is None:
            raise SubjectNotExist()
        if not subject_type.are_in_workspace([user], workspace)[0]:
            raise SubjectNotInWorkspace()
        return user

    def create_subject(
        self, user, team: Team, reference: SubjectReference
    ) -> TeamSubject:
        member = self._find_user(team.workspace, reference)
        team_subject = self._add_member(team, member)
        team_subject_created.send(self, team_subject=team_subject, user=user)
        return team_subject

    def _add_member(self, team: Team, member) -> TeamSubject:
        return TeamSubject.objects.create(
            team=team,
            subject_type=ContentType.objects.get_for_model(member),
            subject_id=member.id,
        )

    def bulk_create_subjects(
        self,
        user,
        team: Team,
        references: Iterable[SubjectReference],
        raise_on_missing: bool = True,
    ) -> List[TeamSubject]:
        """
        Adds the people to the team in one go. A person that is already a member isn't
        added again.

        :raises TeamSubjectBulkDoesNotExist: When a person doesn't exist and
            `raise_on_missing` is set.
        """

        existing_ids = set(
            TeamSubject.objects_and_trash.filter(team=team).values_list(
                "subject_id", flat=True
            )
        )
        created = []
        missing = []
        for reference in references:
            try:
                member = self._find_user(team.workspace, reference)
            except SubjectNotExist:
                missing.append(reference)
                continue
            if member.id in existing_ids:
                continue
            existing_ids.add(member.id)
            created.append(self._add_member(team, member))
        if missing and raise_on_missing:
            raise TeamSubjectBulkDoesNotExist(missing)
        for team_subject in created:
            team_subject_created.send(self, team_subject=team_subject, user=user)
        return created

    def _replace_subjects(self, user, team: Team, references: List[SubjectReference]):
        wanted_users = [self._find_user(team.workspace, ref) for ref in references]
        wanted_ids = {u.id for u in wanted_users}
        current = list(TeamSubject.objects.filter(team=team))
        for team_subject in current:
            if team_subject.subject_id not in wanted_ids:
                self.delete_subject(user, team_subject)
        current_ids = {ts.subject_id for ts in current}
        trashed_ids = set(
            TeamSubject.objects_and_trash.filter(team=team).values_list(
                "subject_id", flat=True
            )
        )
        for member in wanted_users:
            if member.id not in current_ids and member.id not in trashed_ids:
                team_subject = self._add_member(team, member)
                team_subject_created.send(self, team_subject=team_subject, user=user)

    def delete_subject(self, user, team_subject: TeamSubject) -> None:
        team_subject_id = team_subject.id
        TeamSubject.objects_and_trash.filter(id=team_subject_id).delete()
        team_subject_deleted.send(
            self, team_subject=team_subject, team=team_subject.team, user=user
        )

    # ----------------------------------------------------------------------------
    # Invitations

    def get_team_invitation(self, team_invitation_id: int) -> WorkspaceTeamInvitation:
        try:
            return WorkspaceTeamInvitation.objects.select_related(
                "invitation", "team__workspace"
            ).get(id=team_invitation_id)
        except WorkspaceTeamInvitation.DoesNotExist as exc:
            raise TeamInvitationDoesNotExist() from exc

    def list_team_invitations(self, team: Team) -> QuerySet[WorkspaceTeamInvitation]:
        return WorkspaceTeamInvitation.objects.filter(team=team).select_related(
            "invitation"
        )

    def create_team_invitation(
        self, user, team: Team, email: str
    ) -> WorkspaceTeamInvitation:
        """
        Invites the email address to the workspace and adds the person to the team once
        they accept. An invitation that is still pending keeps its workspace role.
        """

        from baserow.core.user.utils import normalize_email_address

        email = normalize_email_address(email)
        workspace = team.workspace
        invitation = WorkspaceInvitation.objects.filter(
            workspace=workspace, email=email
        ).first()
        permissions = (
            invitation.permissions if invitation else NO_ROLE_LOW_PRIORITY_ROLE_UID
        )
        with transaction.atomic():
            invitation = CoreHandler().create_workspace_invitation(
                user, workspace, email, permissions
            )
            team_invitation, _ = WorkspaceTeamInvitation.objects.get_or_create(
                invitation=invitation, team=team
            )
        return team_invitation

    def delete_team_invitation(self, team_invitation: WorkspaceTeamInvitation) -> None:
        team_invitation.delete()

    def add_accepted_invitation_members(self, invitation, user) -> None:
        """Adds a person that accepted the invitation to its teams."""

        team_ids = WorkspaceTeamInvitation.objects.filter(
            invitation=invitation, team__trashed=False
        ).values_list("team_id", flat=True)
        for team in Team.objects.filter(id__in=team_ids):
            already_in = TeamSubject.objects_and_trash.filter(
                team=team, subject_id=user.id
            ).exists()
            if not already_in:
                team_subject = self._add_member(team, user)
                team_subject_created.send(self, team_subject=team_subject, user=None)

    # ----------------------------------------------------------------------------
    # Invitation links

    def get_team_invitation_links(self, team: Team) -> QuerySet:
        return WorkspaceInvitationLink.objects.filter(
            workspace=team.workspace,
            scope_type=ContentType.objects.get_for_model(Team),
            scope_id=team.id,
        ).order_by("id")

    def get_team_invitation_link(self, team: Team, link_id: int):
        from baserow.core.exceptions import WorkspaceInvitationLinkDoesNotExist

        try:
            return self.get_team_invitation_links(team).get(id=link_id)
        except WorkspaceInvitationLink.DoesNotExist as exc:
            raise WorkspaceInvitationLinkDoesNotExist() from exc

    def create_team_invitation_link(
        self, user, team: Team, name: str = ""
    ) -> WorkspaceInvitationLink:
        if not CoreHandler().invitation_link_signups_allowed():
            raise WorkspaceInvitationLinkSignupsDisabled()
        return WorkspaceInvitationLink.objects.create(
            workspace=team.workspace,
            created_by=user,
            name=name,
            permissions=NO_ROLE_LOW_PRIORITY_ROLE_UID,
            scope_type=ContentType.objects.get_for_model(Team),
            scope_id=team.id,
        )

    def update_team_invitation_link(
        self, link: WorkspaceInvitationLink, name=None, password=None
    ) -> WorkspaceInvitationLink:
        update_fields = []
        if name is not None:
            link.name = name
            update_fields.append("name")
        if password is not None:
            link.set_password(password)
            update_fields.append("password")
        if update_fields:
            link.save(update_fields=[*update_fields, "updated_on"])
        return link

    def delete_team_invitation_link(self, link: WorkspaceInvitationLink) -> None:
        link.delete()


class TeamService:
    """The same operations with the permissions of the user checked."""

    def __init__(self):
        self.handler = TeamHandler()

    def list_teams(
        self,
        user,
        workspace: Workspace,
        search: Optional[str] = None,
        sorts: Optional[List[str]] = None,
    ) -> QuerySet:
        CoreHandler().check_permissions(
            user,
            ListTeamsOperationType.type,
            workspace=workspace,
            context=workspace,
        )
        queryset = CoreHandler().filter_queryset(
            user,
            ListTeamsOperationType.type,
            Team.objects.all(),
            workspace=workspace,
        )
        return self.handler.get_teams_queryset(workspace, search, sorts, queryset)

    def get_team(self, user, team_id: int) -> Team:
        team = self.handler.get_team(team_id)
        CoreHandler().check_permissions(
            user, ReadTeamOperationType.type, workspace=team.workspace, context=team
        )
        return team

    def create_team(self, user, workspace: Workspace, name: str, **kwargs) -> Team:
        CoreHandler().check_permissions(
            user, CreateTeamOperationType.type, workspace=workspace, context=workspace
        )
        return self.handler.create_team(user, workspace, name, **kwargs)

    def update_team(self, user, team_id: int, name: str, **kwargs) -> Team:
        with transaction.atomic():
            team = self.handler.get_team_for_update(team_id)
            CoreHandler().check_permissions(
                user,
                UpdateTeamOperationType.type,
                workspace=team.workspace,
                context=team,
            )
            return self.handler.update_team(user, team, name, **kwargs)

    def delete_team(self, user, team_id: int) -> Team:
        with transaction.atomic():
            team = self.handler.get_team_for_update(team_id)
            CoreHandler().check_permissions(
                user,
                DeleteTeamOperationType.type,
                workspace=team.workspace,
                context=team,
            )
            self.handler.delete_team(user, team)
            return team

    def list_subjects(self, user, team_id: int) -> QuerySet[TeamSubject]:
        team = self.handler.get_team(team_id)
        CoreHandler().check_permissions(
            user,
            ListTeamSubjectsOperationType.type,
            workspace=team.workspace,
            context=team,
        )
        return CoreHandler().filter_queryset(
            user,
            ListTeamSubjectsOperationType.type,
            self.handler.get_subjects_queryset(team),
            workspace=team.workspace,
        )

    def create_subject(
        self, user, team_id: int, reference: SubjectReference
    ) -> TeamSubject:
        with transaction.atomic():
            team = self.handler.get_team_for_update(team_id)
            CoreHandler().check_permissions(
                user,
                CreateTeamSubjectOperationType.type,
                workspace=team.workspace,
                context=team,
            )
            return self.handler.create_subject(user, team, reference)

    def get_subject(self, user, team_id: int, team_subject_id: int) -> TeamSubject:
        team_subject = self.handler.get_subject(team_subject_id)
        if team_subject.team_id != int(team_id):
            raise TeamSubjectDoesNotExist()
        CoreHandler().check_permissions(
            user,
            ReadTeamSubjectOperationType.type,
            workspace=team_subject.team.workspace,
            context=team_subject,
        )
        return team_subject

    def delete_subject(self, user, team_id: int, team_subject_id: int) -> None:
        with transaction.atomic():
            team_subject = self.handler.get_subject(team_subject_id)
            if team_subject.team_id != int(team_id):
                raise TeamSubjectDoesNotExist()
            CoreHandler().check_permissions(
                user,
                DeleteTeamSubjectOperationType.type,
                workspace=team_subject.team.workspace,
                context=team_subject,
            )
            self.handler.delete_subject(user, team_subject)

    def _check_invitation_permissions(self, user, team: Team, create_subject_only=True):
        from baserow.core.operations import CreateInvitationsWorkspaceOperationType

        CoreHandler().check_permissions(
            user,
            CreateTeamSubjectOperationType.type,
            workspace=team.workspace,
            context=team,
        )
        CoreHandler().check_permissions(
            user,
            CreateInvitationsWorkspaceOperationType.type,
            workspace=team.workspace,
            context=team.workspace,
        )

    def list_team_invitations(self, user, team_id: int) -> QuerySet:
        from baserow.core.operations import ListInvitationsWorkspaceOperationType

        team = self.handler.get_team(team_id)
        CoreHandler().check_permissions(
            user,
            ListTeamSubjectsOperationType.type,
            workspace=team.workspace,
            context=team,
        )
        CoreHandler().check_permissions(
            user,
            ListInvitationsWorkspaceOperationType.type,
            workspace=team.workspace,
            context=team.workspace,
        )
        return self.handler.list_team_invitations(team)

    def create_team_invitation(
        self, user, team_id: int, email: str
    ) -> WorkspaceTeamInvitation:
        team = self.handler.get_team(team_id)
        self._check_invitation_permissions(user, team)
        return self.handler.create_team_invitation(user, team, email)

    def delete_team_invitation(
        self, user, team_id: int, team_invitation_id: int
    ) -> None:
        team = self.handler.get_team(team_id)
        CoreHandler().check_permissions(
            user,
            CreateTeamSubjectOperationType.type,
            workspace=team.workspace,
            context=team,
        )
        team_invitation = self.handler.get_team_invitation(team_invitation_id)
        if team_invitation.team_id != team.id:
            raise TeamInvitationDoesNotExist()
        self.handler.delete_team_invitation(team_invitation)

    def _check_link_permissions(self, user, team: Team):
        from baserow.core.operations import CreateInvitationLinkWorkspaceOperationType

        CoreHandler().check_permissions(
            user,
            CreateTeamSubjectOperationType.type,
            workspace=team.workspace,
            context=team,
        )
        CoreHandler().check_permissions(
            user,
            CreateInvitationLinkWorkspaceOperationType.type,
            workspace=team.workspace,
            context=team.workspace,
        )

    def list_team_invitation_links(self, user, team_id: int) -> QuerySet:
        team = self.handler.get_team(team_id)
        self._check_link_permissions(user, team)
        return self.handler.get_team_invitation_links(team)

    def create_team_invitation_link(
        self, user, team_id: int, name: str = ""
    ) -> WorkspaceInvitationLink:
        team = self.handler.get_team(team_id)
        self._check_link_permissions(user, team)
        return self.handler.create_team_invitation_link(user, team, name)

    def update_team_invitation_link(
        self, user, team_id: int, link_id: int, **kwargs
    ) -> WorkspaceInvitationLink:
        team = self.handler.get_team(team_id)
        self._check_link_permissions(user, team)
        link = self.handler.get_team_invitation_link(team, link_id)
        return self.handler.update_team_invitation_link(link, **kwargs)

    def delete_team_invitation_link(self, user, team_id: int, link_id: int) -> None:
        team = self.handler.get_team(team_id)
        self._check_link_permissions(user, team)
        link = self.handler.get_team_invitation_link(team, link_id)
        self.handler.delete_team_invitation_link(link)
