"""
Invitations and invitation links that give a role on one application, table or view
instead of a role on the whole workspace.
"""

from typing import List, Optional

from django.db import transaction
from django.db.models import QuerySet

from baserow.core.exceptions import (
    InvalidWorkspaceRole,
    WorkspaceInvitationLinkDoesNotExist,
    WorkspaceInvitationLinkSignupsDisabled,
)
from baserow.core.handler import CoreHandler
from baserow.core.models import (
    Workspace,
    WorkspaceInvitation,
    WorkspaceInvitationLink,
)
from baserow.core.user.utils import normalize_email_address

from .constants import NO_ROLE_LOW_PRIORITY_ROLE_UID, get_no_access_role_uid
from .exceptions import (
    ScopedInvitationDoesNotExist,
    ScopeNotExist,
)
from .handler import RoleAssignmentHandler
from .models import WorkspaceScopedInvitation
from .roles import CachedRole


class ScopedInvitationHandler:
    """Scoped invitations and the links to a scope, checked for the user."""

    def __init__(self):
        self.roles = RoleAssignmentHandler()

    # ----------------------------------------------------------------------------
    # Permissions

    def check_scoped_invitation_permissions(
        self, user, workspace: Workspace, scope, operation: str = "UPDATE"
    ) -> None:
        """
        :param operation: `READ` or `UPDATE`.
        :raises ScopeNotExist: When the scope can't carry an invitation.
        """

        if (
            isinstance(scope, Workspace)
            or self.roles.get_scope_workspace(scope) != workspace
            or not self.roles.is_role_assignable_scope(scope)
            or not self.roles.is_scope_supported_for_invitations(scope)
        ):
            raise ScopeNotExist()
        self.roles.check_scope_permission(user, workspace, scope, operation)

    def _raise_if_scope_gone(self, scope) -> None:
        if scope is None or self.roles.is_scope_trashed(scope):
            raise ScopeNotExist()

    # ----------------------------------------------------------------------------
    # Invitations

    def get_scoped_invitations(
        self, workspace: Workspace, scope
    ) -> QuerySet[WorkspaceScopedInvitation]:
        return WorkspaceScopedInvitation.objects.filter(
            invitation__workspace=workspace,
            scope_type=self.roles._scope_content_type(scope),
            scope_id=scope.id,
        ).select_related("invitation", "role", "scope_type")

    def get_scoped_invitation(self, scoped_invitation_id: int):
        try:
            return WorkspaceScopedInvitation.objects.select_related(
                "invitation__workspace", "role", "scope_type"
            ).get(id=scoped_invitation_id)
        except WorkspaceScopedInvitation.DoesNotExist as exc:
            raise ScopedInvitationDoesNotExist() from exc

    def create_scoped_invitation(
        self,
        user,
        workspace: Workspace,
        email: str,
        role: CachedRole,
        scope,
    ) -> WorkspaceScopedInvitation:
        self.check_scoped_invitation_permissions(user, workspace, scope, "UPDATE")
        self._raise_if_scope_gone(scope)
        self.roles.ensure_role_in_workspace(role, workspace)

        email = normalize_email_address(email)
        existing = WorkspaceInvitation.objects.filter(
            workspace=workspace, email=email
        ).first()
        permissions = (
            existing.permissions if existing else NO_ROLE_LOW_PRIORITY_ROLE_UID
        )

        with transaction.atomic():
            invitation = CoreHandler().create_workspace_invitation(
                user, workspace, email, permissions
            )
            scoped_invitation, _ = WorkspaceScopedInvitation.objects.update_or_create(
                invitation=invitation,
                scope_type=self.roles._scope_content_type(scope),
                scope_id=scope.id,
                defaults={"role_id": role.id},
            )
        return scoped_invitation

    def _load_scope(self, scoped_invitation: WorkspaceScopedInvitation):
        scope = scoped_invitation.scope
        self._raise_if_scope_gone(scope)
        return scope

    def update_scoped_invitation(
        self, user, scoped_invitation: WorkspaceScopedInvitation, role: CachedRole
    ) -> WorkspaceScopedInvitation:
        workspace = scoped_invitation.invitation.workspace
        scope = self._load_scope(scoped_invitation)
        self.check_scoped_invitation_permissions(user, workspace, scope, "UPDATE")
        self.roles.ensure_role_in_workspace(role, workspace)
        scoped_invitation.role_id = role.id
        scoped_invitation.save(update_fields=["role", "updated_on"])
        return scoped_invitation

    def delete_scoped_invitation(
        self, user, scoped_invitation: WorkspaceScopedInvitation
    ) -> None:
        workspace = scoped_invitation.invitation.workspace
        scope = self._load_scope(scoped_invitation)
        self.check_scoped_invitation_permissions(user, workspace, scope, "UPDATE")
        scoped_invitation.delete()

    def get_readable_scoped_invitations(
        self, user, workspace: Workspace, invitation_ids: List[int]
    ) -> List[WorkspaceScopedInvitation]:
        """
        The scoped invitations of the invitations whose scope still exists and has its
        roles readable by the user.
        """

        from baserow.core.types import PermissionCheck

        scoped_invitations = list(
            WorkspaceScopedInvitation.objects.filter(
                invitation_id__in=invitation_ids, invitation__workspace=workspace
            ).select_related("invitation", "role", "scope_type")
        )
        candidates = []
        for scoped_invitation in scoped_invitations:
            scope = scoped_invitation.scope
            if scope is None or self.roles.is_scope_trashed(scope):
                continue
            candidates.append((scoped_invitation, scope))
        checks = {
            id(scoped): PermissionCheck(
                user, self.roles.get_scope_operation_name(scope, "READ"), scope
            )
            for scoped, scope in candidates
        }
        results = CoreHandler().check_multiple_permissions(
            list(checks.values()), workspace=workspace
        )
        return [
            scoped
            for scoped, _ in candidates
            if results.get(checks[id(scoped)]) is True
        ]

    def assign_scoped_invitation_roles(self, invitation, user) -> None:
        """Gives the person who accepted the invitation the roles it carries."""

        for scoped_invitation in WorkspaceScopedInvitation.objects.filter(
            invitation=invitation
        ).select_related("role", "scope_type"):
            scope = scoped_invitation.scope
            if scope is None or self.roles.is_scope_trashed(scope):
                continue
            self.roles.assign_role(
                user,
                invitation.workspace,
                self.roles.get_role_by_id(scoped_invitation.role_id),
                scope,
            )

    # ----------------------------------------------------------------------------
    # Links

    def get_scoped_invitation_links(
        self, workspace: Workspace, scope
    ) -> QuerySet[WorkspaceInvitationLink]:
        return WorkspaceInvitationLink.objects.filter(
            workspace=workspace,
            scope_type=self.roles._scope_content_type(scope),
            scope_id=scope.id,
        ).order_by("id")

    def get_scoped_invitation_link(
        self, invitation_link_id: int
    ) -> WorkspaceInvitationLink:
        try:
            return WorkspaceInvitationLink.objects.select_related(
                "workspace", "scope_type"
            ).get(id=invitation_link_id, scope_type__isnull=False)
        except WorkspaceInvitationLink.DoesNotExist as exc:
            raise WorkspaceInvitationLinkDoesNotExist() from exc

    def _validate_link_role(self, role: CachedRole, workspace: Workspace) -> None:
        self.roles.ensure_role_in_workspace(role, workspace)
        if role.uid in (
            get_no_access_role_uid(),
            NO_ROLE_LOW_PRIORITY_ROLE_UID,
        ):
            raise InvalidWorkspaceRole()
        CoreHandler().raise_if_invalid_workspace_role(role.uid, workspace)

    def is_supported_invitation_link_scope(self, scope) -> bool:
        return self.roles.is_scope_supported_for_invitations(scope)

    def create_scoped_invitation_link(
        self, user, workspace: Workspace, scope, role: CachedRole, name: str = ""
    ) -> WorkspaceInvitationLink:
        self.check_scoped_invitation_permissions(user, workspace, scope, "UPDATE")
        self._raise_if_scope_gone(scope)
        self._validate_link_role(role, workspace)
        if not CoreHandler().invitation_link_signups_allowed():
            raise WorkspaceInvitationLinkSignupsDisabled()
        return WorkspaceInvitationLink.objects.create(
            workspace=workspace,
            created_by=user,
            name=name,
            permissions=role.uid,
            scope_type=self.roles._scope_content_type(scope),
            scope_id=scope.id,
        )

    def _load_link_scope(self, link: WorkspaceInvitationLink):
        scope = link.scope
        self._raise_if_scope_gone(scope)
        return scope

    def update_scoped_invitation_link(
        self,
        user,
        link: WorkspaceInvitationLink,
        role: Optional[CachedRole] = None,
        name: Optional[str] = None,
        password: Optional[str] = None,
    ) -> WorkspaceInvitationLink:
        scope = self._load_link_scope(link)
        self.check_scoped_invitation_permissions(user, link.workspace, scope, "UPDATE")
        update_fields = ["updated_on"]
        if role is not None:
            self._validate_link_role(role, link.workspace)
            link.permissions = role.uid
            update_fields.append("permissions")
        if name is not None:
            link.name = name
            update_fields.append("name")
        if password is not None:
            link.set_password(password)
            update_fields.append("password")
        link.save(update_fields=update_fields)
        return link

    def delete_scoped_invitation_link(
        self, user, link: WorkspaceInvitationLink
    ) -> None:
        scope = self._load_link_scope(link)
        self.check_scoped_invitation_permissions(user, link.workspace, scope, "UPDATE")
        link.delete()
