from collections import defaultdict
from typing import List, Optional, Tuple

from django.contrib.contenttypes.models import ContentType

from rest_framework import serializers

from baserow.core.identities.exceptions import IdentityCannotBeScoped
from baserow.core.identities.registries import IdentityExtensionType
from baserow.core.models import User, WorkspaceUser

from .constants import NO_ACCESS_ROLE_UID, NO_ROLE_LOW_PRIORITY_ROLE_UID
from .exceptions import RoleNotExist
from .handler import NewRoleAssignment, RoleAssignmentHandler
from .models import Team, TeamSubject
from .roles import role_cache
from .signals import team_subject_created, team_subject_deleted


class IdentityTeamsExtensionType(IdentityExtensionType):
    """
    Puts identities in teams, and lets an identity get roles on single applications
    instead of on the whole workspace.
    """

    type = "rbac_teams"

    request_fields = {
        "team_ids": serializers.ListField(
            child=serializers.IntegerField(),
            required=False,
            help_text="The ids of the teams the identity is a member of.",
        )
    }
    list_response_fields = {
        "teams": serializers.ListField(
            child=serializers.DictField(),
            read_only=True,
            help_text="The teams the identity is a member of.",
        )
    }

    def _workspace(self, identity):
        return (
            WorkspaceUser.objects_and_identities.select_related("workspace")
            .get(user=identity)
            .workspace
        )

    def _set_teams(self, identity, team_ids, user, workspace) -> None:
        wanted = set(
            Team.objects.filter(workspace=workspace, id__in=team_ids).values_list(
                "id", flat=True
            )
        )
        user_type = ContentType.objects.get_for_model(User)
        current = {
            ts.team_id: ts
            for ts in TeamSubject.objects.filter(
                team__workspace=workspace,
                subject_type=user_type,
                subject_id=identity.id,
            ).select_related("team")
        }
        for team_id, team_subject in current.items():
            if team_id not in wanted:
                TeamSubject.objects_and_trash.filter(id=team_subject.id).delete()
                team_subject_deleted.send(
                    self, team_subject=team_subject, team=team_subject.team, user=user
                )
        for team_id in wanted - set(current):
            team_subject = TeamSubject.objects.create(
                team_id=team_id, subject_type=user_type, subject_id=identity.id
            )
            team_subject_created.send(self, team_subject=team_subject, user=user)

    def create(self, identity, values, user):
        if values.get("team_ids"):
            self._set_teams(
                identity, values["team_ids"], user, self._workspace(identity)
            )

    def update(self, identity, values, user):
        if "team_ids" in values:
            self._set_teams(
                identity, values["team_ids"], user, self._workspace(identity)
            )

    def role_uid_exists(self, role_uid, workspace) -> Optional[bool]:
        role = role_cache.by_uid("BUILDER" if role_uid == "MEMBER" else role_uid)
        return role is not None and not role.hidden

    def get_default_role_uid(self, workspace):
        return NO_ACCESS_ROLE_UID

    def can_scope_to_applications(self, user, workspace) -> bool:
        return True

    def scope_to_applications(self, identity, applications, user, roles) -> None:
        workspace = self._workspace(identity)
        workspace_user = WorkspaceUser.objects_and_identities.get(
            user=identity, workspace=workspace
        )
        if workspace_user.permissions not in (
            NO_ACCESS_ROLE_UID,
            NO_ROLE_LOW_PRIORITY_ROLE_UID,
        ):
            raise IdentityCannotBeScoped()
        handler = RoleAssignmentHandler()
        role_per_application = dict(roles)
        new_assignments: List[NewRoleAssignment] = []
        for application in applications:
            role_uid = role_per_application.get(application.id)
            if role_uid is None:
                continue
            try:
                role = handler.get_assignable_role_by_uid(role_uid, workspace)
            except RoleNotExist:
                continue
            if role.uid in (NO_ACCESS_ROLE_UID, NO_ROLE_LOW_PRIORITY_ROLE_UID):
                continue
            new_assignments.append(NewRoleAssignment(identity, role, application))
        if new_assignments:
            handler.assign_role_batch_for_user(user, workspace, new_assignments)

    def get_application_roles(self, identity) -> Optional[List[Tuple[int, str]]]:
        from baserow.core.models import Application

        from .models import RoleAssignment

        application_type = ContentType.objects.get_for_model(Application)
        user_type = ContentType.objects.get_for_model(User)
        return list(
            RoleAssignment.objects.filter(
                subject_type=user_type,
                subject_id=identity.id,
                scope_type=application_type,
            ).values_list("scope_id", "role__uid")
        )

    def filter_readable_application_roles(self, roles: list, user, workspace) -> list:
        from baserow.core.handler import CoreHandler
        from baserow.core.models import Application
        from baserow.core.types import PermissionCheck

        from .operations import ReadRoleApplicationOperationType

        applications = {
            a.id: a
            for a in Application.objects.filter(
                id__in=[app_id for app_id, _ in roles], workspace=workspace
            )
        }
        checks = {
            app_id: PermissionCheck(user, ReadRoleApplicationOperationType.type, app)
            for app_id, app in applications.items()
        }
        results = CoreHandler().check_multiple_permissions(
            list(checks.values()), workspace=workspace
        )
        return [
            (app_id, role_uid)
            for app_id, role_uid in roles
            if app_id in checks and results.get(checks[app_id]) is True
        ]

    def annotate_serialized_identities(
        self, workspace, identities, serialized_identities, user
    ):
        teams_per_identity = defaultdict(list)
        for membership in TeamSubject.objects.filter(
            team__workspace=workspace,
            team__trashed=False,
            subject_type=ContentType.objects.get_for_model(User),
            subject_id__in=[i.id for i in identities],
        ).select_related("team"):
            teams_per_identity[membership.subject_id].append(
                {"id": membership.team_id, "name": membership.team.name}
            )
        for identity, serialized in zip(identities, serialized_identities):
            serialized["teams"] = sorted(
                teams_per_identity.get(identity.id, []),
                key=lambda t: (t["name"], t["id"]),
            )
        return serialized_identities
