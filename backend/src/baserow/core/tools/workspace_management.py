"""
Workspace management tools shared by the clients that act for a user: the
workspace itself, its members and invitations, applications, snapshots,
integrations, notifications and async jobs.

Each tool acts on the workspace of the context and mirrors the permission checks of
the REST views, so a member only does what their role allows in the web app. Objects
of another workspace are reported as not found.
"""

from typing import Annotated, Any

from django.db import transaction
from django.db.models import Q

from pydantic import Field

from baserow.core.action.registries import action_type_registry
from baserow.core.actions import (
    CreateWorkspaceActionType,
    DeleteApplicationActionType,
    DeleteWorkspaceActionType,
    DeleteWorkspaceInvitationActionType,
    LeaveWorkspaceActionType,
    UpdateWorkspaceActionType,
    UpdateWorkspaceInvitationActionType,
)
from baserow.core.exceptions import (
    ApplicationDoesNotExist,
    CannotChangeYourOwnWorkspaceRole,
    CannotDeleteYourselfFromWorkspace,
    InvalidWorkspaceRole,
    LastAdminOfWorkspace,
    PermissionException,
    WorkspaceInvitationDoesNotExist,
    WorkspaceUserAlreadyExists,
    WorkspaceUserDoesNotExist,
)
from baserow.core.handler import CoreHandler
from baserow.core.integrations.actions import (
    CreateIntegrationActionType,
    DeleteIntegrationActionType,
    UpdateIntegrationActionType,
)
from baserow.core.integrations.handler import IntegrationHandler
from baserow.core.integrations.registries import integration_type_registry
from baserow.core.integrations.service import IntegrationService
from baserow.core.jobs.exceptions import JobDoesNotExist, MaxJobCountExceeded
from baserow.core.jobs.handler import JobHandler
from baserow.core.jobs.registries import job_type_registry
from baserow.core.models import (
    Application,
    WorkspaceInvitation,
    WorkspaceUser,
)
from baserow.core.notifications.exceptions import NotificationDoesNotExist
from baserow.core.notifications.handler import NotificationHandler
from baserow.core.operations import (
    ListInvitationsWorkspaceOperationType,
    ListWorkspaceUsersWorkspaceOperationType,
    ReadWorkspaceOperationType,
)
from baserow.core.service import CoreService
from baserow.core.snapshots.exceptions import (
    MaximumSnapshotsReached,
    SnapshotDoesNotExist,
    SnapshotIsBeingDeleted,
    SnapshotIsBeingRestored,
    SnapshotNameNotUnique,
)
from baserow.core.snapshots.handler import SnapshotHandler
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.errors import ToolFailedError
from baserow.core.tools.management import (
    Page,
    PageSize,
    paginate,
    plain,
    translate_errors,
)

WorkspaceName = Annotated[str, Field(min_length=1, max_length=165)]
WorkspaceRole = Annotated[
    str,
    Field(
        description=(
            "The role: ADMIN can manage the workspace and its members, MEMBER can "
            "edit data, BUILDER, VIEWER and COMMENTER are available when the "
            "workspace supports roles."
        )
    ),
]
ApplicationId = Annotated[int, Field(ge=1, description="The id of the application.")]
JobId = Annotated[int, Field(ge=1, description="The id of the job.")]

MEMBERSHIP_ERRORS = {
    WorkspaceUserDoesNotExist: "The member doesn't exist in this workspace.",
    CannotChangeYourOwnWorkspaceRole: "You can't change your own role.",
    InvalidWorkspaceRole: "That role isn't available in this workspace.",
    LastAdminOfWorkspace: "The workspace needs at least one admin.",
    CannotDeleteYourselfFromWorkspace: "Use leave_workspace to leave the workspace.",
    WorkspaceUserAlreadyExists: "The user is already a member.",
}
INVITATION_ERRORS = {
    WorkspaceInvitationDoesNotExist: "The invitation doesn't exist in this workspace.",
    InvalidWorkspaceRole: "That role isn't available in this workspace.",
}
JOB_ERRORS = {
    MaxJobCountExceeded: "Too many jobs of this kind are running. Try again later.",
    JobDoesNotExist: "The job doesn't exist.",
}
SNAPSHOT_ERRORS = {
    SnapshotDoesNotExist: "The snapshot doesn't exist.",
    SnapshotIsBeingRestored: "The snapshot is being restored.",
    SnapshotIsBeingDeleted: "The snapshot is being deleted.",
    SnapshotNameNotUnique: "A snapshot with this name already exists.",
    MaximumSnapshotsReached: "The application can't hold more snapshots.",
    MaxJobCountExceeded: "Too many snapshot jobs are running. Try again later.",
}


def _role(membership: WorkspaceUser) -> str:
    return CoreHandler().get_workspace_user_role_uid(membership)


def _serialize_member(membership: WorkspaceUser) -> dict[str, Any]:
    return {
        "id": membership.id,
        "user_id": membership.user_id,
        "name": membership.user.first_name,
        "email": membership.user.email,
        "permissions": membership.permissions,
        "role_uid": _role(membership),
        "created_on": membership.created_on,
        "to_be_deleted": membership.user.profile.to_be_deleted,
    }


def _serialize_invitation(invitation: WorkspaceInvitation) -> dict[str, Any]:
    return {
        "id": invitation.id,
        "email": invitation.email,
        "permissions": invitation.permissions,
        "created_on": invitation.created_on,
    }


def _get_application(ctx: ToolContext, application_id: int) -> Application:
    """
    The application of the context's workspace, as the user can see it.

    :raises ApplicationDoesNotExist: When it doesn't exist, is in another workspace
        or is hidden from the user.
    """

    try:
        return CoreService().get_application(
            ctx.user,
            application_id,
            specific=True,
            base_queryset=Application.objects.filter(workspace=ctx.workspace),
        )
    except PermissionException:
        raise ApplicationDoesNotExist(application_id)


def _serialize_job(job) -> dict[str, Any]:
    from baserow.api.jobs.serializers import JobSerializer

    return plain(job_type_registry.get_serializer(job, JobSerializer).data)


@tool_execution
def list_workspaces(ctx: ToolContext) -> list[dict[str, Any]]:
    """
    The workspace this connection is bound to, with your role in it. A connection
    only ever works with this one workspace.
    """

    CoreHandler().check_permissions(
        ctx.user,
        ReadWorkspaceOperationType.type,
        workspace=ctx.workspace,
        context=ctx.workspace,
    )
    membership = WorkspaceUser.objects.select_related("user__profile").get(
        user=ctx.user, workspace=ctx.workspace
    )
    return plain(
        [
            {
                "id": ctx.workspace.id,
                "name": ctx.workspace.name,
                "permissions": membership.permissions,
                "role_uid": _role(membership),
                "member_count": WorkspaceUser.objects.filter(
                    workspace=ctx.workspace
                ).count(),
            }
        ]
    )


@tool_execution
def create_workspace(ctx: ToolContext, name: WorkspaceName) -> dict[str, Any]:
    """
    Create a new workspace and become its admin. This connection stays bound to its
    current workspace, so the new workspace is only reachable from the Baserow web
    app or a new connection.
    """

    with transaction.atomic():
        membership = action_type_registry.get_by_type(CreateWorkspaceActionType).do(
            ctx.user, name
        )
    return {"id": membership.workspace_id, "name": membership.workspace.name}


@tool_execution
def update_workspace(ctx: ToolContext, name: WorkspaceName) -> dict[str, Any]:
    """Rename the workspace."""

    with transaction.atomic():
        workspace = CoreHandler().get_workspace_for_update(ctx.workspace.id)
        workspace = action_type_registry.get_by_type(UpdateWorkspaceActionType).do(
            ctx.user, workspace, name
        )
    return {"id": workspace.id, "name": workspace.name}


@tool_execution
def delete_workspace(ctx: ToolContext) -> dict[str, Any]:
    """
    Move the workspace and everything in it to the trash. It is permanently deleted
    after the trash retention period, and it can be restored from the Baserow trash
    until then. This connection stops working once the workspace is deleted.
    """

    with transaction.atomic():
        workspace = CoreHandler().get_workspace_for_update(ctx.workspace.id)
        action_type_registry.get_by_type(DeleteWorkspaceActionType).do(
            ctx.user, workspace
        )
    return {"deleted": True, "workspace_id": ctx.workspace.id}


@tool_execution
def leave_workspace(ctx: ToolContext) -> dict[str, Any]:
    """
    Leave the workspace. You lose access to it and this connection stops working.
    The last admin of a workspace can't leave.
    """

    with translate_errors(MEMBERSHIP_ERRORS):
        with transaction.atomic():
            action_type_registry.get_by_type(LeaveWorkspaceActionType).do(
                ctx.user, CoreHandler().get_workspace(ctx.workspace.id)
            )
    return {"left": True, "workspace_id": ctx.workspace.id}


@tool_execution
def list_workspace_members(
    ctx: ToolContext,
    search: Annotated[str | None, Field(max_length=200)] = None,
) -> list[dict[str, Any]]:
    """List the members of the workspace with their role. Needs admin rights."""

    CoreHandler().check_permissions(
        ctx.user,
        ListWorkspaceUsersWorkspaceOperationType.type,
        workspace=ctx.workspace,
        context=ctx.workspace,
    )
    memberships = WorkspaceUser.objects.filter(workspace=ctx.workspace).select_related(
        "user", "user__profile"
    )
    if search:
        memberships = memberships.filter(
            Q(user__first_name__icontains=search) | Q(user__email__icontains=search)
        )
    return plain([_serialize_member(m) for m in memberships.order_by("id")])


@tool_execution
def update_workspace_member(
    ctx: ToolContext,
    workspace_user_id: Annotated[
        int,
        Field(ge=1, description="The `id` of the member from list_workspace_members."),
    ],
    permissions: WorkspaceRole,
) -> dict[str, Any]:
    """
    Change the role of a member of the workspace. Needs admin rights. You can't
    change your own role.
    """

    with translate_errors(MEMBERSHIP_ERRORS):
        with transaction.atomic():
            membership = CoreHandler().get_workspace_user(
                workspace_user_id,
                base_queryset=WorkspaceUser.objects.filter(
                    workspace=ctx.workspace
                ).select_for_update(of=("self",)),
            )
            membership = CoreHandler().update_workspace_user(
                ctx.user, membership, permissions=permissions
            )
    membership = WorkspaceUser.objects.select_related("user__profile").get(
        id=membership.id
    )
    return plain(_serialize_member(membership))


@tool_execution
def remove_workspace_member(
    ctx: ToolContext,
    workspace_user_id: Annotated[
        int,
        Field(ge=1, description="The `id` of the member from list_workspace_members."),
    ],
) -> dict[str, Any]:
    """
    Remove a member from the workspace. Needs admin rights. The member loses access
    and their connected apps are disconnected. To leave yourself, use
    leave_workspace.
    """

    with translate_errors(MEMBERSHIP_ERRORS):
        with transaction.atomic():
            membership = CoreHandler().get_workspace_user(
                workspace_user_id,
                base_queryset=WorkspaceUser.objects.filter(
                    workspace=ctx.workspace
                ).select_for_update(of=("self",)),
            )
            CoreHandler().delete_workspace_user(ctx.user, membership)
    return {"removed": True, "workspace_user_id": workspace_user_id}


@tool_execution
def list_workspace_invitations(ctx: ToolContext) -> list[dict[str, Any]]:
    """List the pending invitations of the workspace. Needs admin rights."""

    CoreHandler().check_permissions(
        ctx.user,
        ListInvitationsWorkspaceOperationType.type,
        workspace=ctx.workspace,
        context=ctx.workspace,
    )
    invitations = WorkspaceInvitation.objects.filter(workspace=ctx.workspace)
    return plain([_serialize_invitation(i) for i in invitations.order_by("id")])


@tool_execution
def create_workspace_invitation(
    ctx: ToolContext,
    email: Annotated[str, Field(max_length=254, description="The email to invite.")],
    permissions: WorkspaceRole,
) -> dict[str, Any]:
    """
    Invite a person to the workspace by email with a role. Needs admin rights. An
    invitation email is sent to the address.
    """

    from baserow.core.actions import CreateWorkspaceInvitationActionType

    with translate_errors(INVITATION_ERRORS):
        with transaction.atomic():
            invitation = action_type_registry.get_by_type(
                CreateWorkspaceInvitationActionType
            ).do(
                ctx.user,
                CoreHandler().get_workspace(ctx.workspace.id),
                email,
                permissions,
            )
    return plain(_serialize_invitation(invitation))


def _get_invitation(ctx: ToolContext, invitation_id: int) -> WorkspaceInvitation:
    return CoreHandler().get_workspace_invitation(
        invitation_id,
        base_queryset=WorkspaceInvitation.objects.filter(workspace=ctx.workspace),
    )


@tool_execution
def update_workspace_invitation(
    ctx: ToolContext,
    invitation_id: Annotated[int, Field(ge=1)],
    permissions: WorkspaceRole,
) -> dict[str, Any]:
    """Change the role a pending invitation gives. Needs admin rights."""

    with translate_errors(INVITATION_ERRORS):
        with transaction.atomic():
            invitation = action_type_registry.get_by_type(
                UpdateWorkspaceInvitationActionType
            ).do(ctx.user, _get_invitation(ctx, invitation_id), permissions)
    return plain(_serialize_invitation(invitation))


@tool_execution
def delete_workspace_invitation(
    ctx: ToolContext, invitation_id: Annotated[int, Field(ge=1)]
) -> dict[str, Any]:
    """Withdraw a pending invitation. Needs admin rights."""

    with translate_errors(INVITATION_ERRORS):
        with transaction.atomic():
            action_type_registry.get_by_type(DeleteWorkspaceInvitationActionType).do(
                ctx.user, _get_invitation(ctx, invitation_id)
            )
    return {"deleted": True, "invitation_id": invitation_id}


@tool_execution
def delete_workspace_application(
    ctx: ToolContext, application_id: ApplicationId
) -> dict[str, Any]:
    """
    Move an application (database, application builder, automation or dashboard)
    and everything in it to the trash. It can be restored from the Baserow trash
    until the trash retention period ends.
    """

    with transaction.atomic():
        application = _get_application(ctx, application_id)
        action_type_registry.get_by_type(DeleteApplicationActionType).do(
            ctx.user, application
        )
    return {"deleted": True, "application_id": application_id}


@tool_execution
def duplicate_workspace_application(
    ctx: ToolContext, application_id: ApplicationId
) -> dict[str, Any]:
    """
    Start duplicating an application in the workspace. Returns the job; read its
    progress with get_job.
    """

    with translate_errors(JOB_ERRORS):
        _get_application(ctx, application_id)
        job = JobHandler().create_and_start_job(
            ctx.user, "duplicate_application", application_id=application_id
        )
    return _serialize_job(job)


@tool_execution
def export_workspace_applications(
    ctx: ToolContext,
    application_ids: Annotated[
        list[int] | None,
        Field(description="The applications to export, all of them when empty."),
    ] = None,
    only_structure: Annotated[
        bool, Field(description="Export without the rows and other data.")
    ] = False,
) -> dict[str, Any]:
    """
    Start exporting applications of the workspace to a downloadable ZIP file.
    Returns the job; read its progress and the file with get_job.
    """

    with translate_errors(JOB_ERRORS):
        for application_id in application_ids or []:
            _get_application(ctx, application_id)
        job = JobHandler().create_and_start_job(
            ctx.user,
            "export_applications",
            workspace_id=ctx.workspace.id,
            application_ids=application_ids or None,
            only_structure=only_structure,
        )
    return _serialize_job(job)


@tool_execution
def get_job(ctx: ToolContext, job_id: JobId) -> dict[str, Any]:
    """
    The state and progress of an asynchronous job started by you, like a duplicate,
    export, snapshot creation or restore.
    """

    with translate_errors(JOB_ERRORS):
        job = JobHandler().get_job(ctx.user, job_id)
    return _serialize_job(job)


def _serialize_snapshot(snapshot) -> dict[str, Any]:
    return {
        "id": snapshot.id,
        "name": snapshot.name,
        "application_id": snapshot.snapshot_from_application_id,
        "created_at": snapshot.created_at,
        "created_by": snapshot.created_by.first_name if snapshot.created_by else None,
        "created_automatically": snapshot.created_automatically,
        "protected": snapshot.protected,
    }


def _get_snapshot(ctx: ToolContext, snapshot_id: int):
    from baserow.core.models import Snapshot

    snapshot = (
        Snapshot.objects.filter(
            id=snapshot_id, snapshot_from_application__workspace=ctx.workspace
        )
        .select_related("created_by")
        .first()
    )
    if snapshot is None:
        raise SnapshotDoesNotExist(snapshot_id)
    return snapshot


@tool_execution
def list_snapshots(ctx: ToolContext, application_id: ApplicationId) -> list[dict]:
    """List the snapshots (restorable backups) of an application."""

    with translate_errors(SNAPSHOT_ERRORS):
        _get_application(ctx, application_id)
        snapshots = SnapshotHandler().list(application_id, ctx.user)
    return plain([_serialize_snapshot(s) for s in snapshots])


@tool_execution
def create_snapshot(
    ctx: ToolContext,
    application_id: ApplicationId,
    name: Annotated[str, Field(min_length=1, max_length=160)],
    protected: Annotated[
        bool, Field(description="A protected snapshot is never replaced automatically.")
    ] = True,
) -> dict[str, Any]:
    """
    Start creating a snapshot of an application. Returns the job; read its progress
    with get_job.
    """

    with translate_errors(SNAPSHOT_ERRORS):
        _get_application(ctx, application_id)
        with transaction.atomic():
            job = SnapshotHandler().start_create_job(
                application_id, ctx.user, name, protected
            )
    return _serialize_job(job)


@tool_execution
def restore_snapshot(
    ctx: ToolContext, snapshot_id: Annotated[int, Field(ge=1)]
) -> dict[str, Any]:
    """
    Start restoring a snapshot as a new application next to the original; nothing
    is overwritten. Returns the job; read its progress with get_job.
    """

    with translate_errors(SNAPSHOT_ERRORS):
        _get_snapshot(ctx, snapshot_id)
        with transaction.atomic():
            job = SnapshotHandler().start_restore_job(snapshot_id, ctx.user)
    return _serialize_job(job)


@tool_execution
def delete_snapshot(
    ctx: ToolContext, snapshot_id: Annotated[int, Field(ge=1)]
) -> dict[str, Any]:
    """Permanently delete a snapshot. The application itself isn't touched."""

    from baserow.core.snapshots.actions import DeleteSnapshotActionType

    with translate_errors(SNAPSHOT_ERRORS):
        _get_snapshot(ctx, snapshot_id)
        with transaction.atomic():
            action_type_registry.get_by_type(DeleteSnapshotActionType).do(
                ctx.user, snapshot_id
            )
    return {"deleted": True, "snapshot_id": snapshot_id}


def _serialize_integration(integration) -> dict[str, Any]:
    # Only the identity: integrations of external services hold credentials.
    return {
        "id": integration.id,
        "name": integration.name,
        "type": integration_type_registry.get_by_model(integration.specific_class).type,
        "application_id": integration.application_id,
    }


def _get_integration(ctx: ToolContext, integration_id: int):
    integration = IntegrationHandler().get_integration_for_update(integration_id)
    if integration.application.workspace_id != ctx.workspace.id:
        raise ApplicationDoesNotExist(integration_id)
    return integration


@tool_execution
def list_integrations(
    ctx: ToolContext, application_id: ApplicationId
) -> list[dict[str, Any]]:
    """
    List the integrations of an application. Credentials of integrations are never
    returned.
    """

    application = _get_application(ctx, application_id)
    integrations = IntegrationService().get_integrations(ctx.user, application)
    return plain([_serialize_integration(i) for i in integrations])


@tool_execution
def create_integration(
    ctx: ToolContext,
    application_id: ApplicationId,
    type: Annotated[
        str, Field(description="The integration type, for example `local_baserow`.")
    ],
    name: Annotated[str, Field(min_length=1, max_length=255)],
) -> dict[str, Any]:
    """
    Create an integration in an application. Only integrations that need no
    credentials can be created here; set up the others in the Baserow web app.
    """

    with transaction.atomic():
        application = _get_application(ctx, application_id)
        integration = action_type_registry.get_by_type(CreateIntegrationActionType).do(
            ctx.user,
            integration_type_registry.get(type),
            application,
            name=name,
        )
    return plain(_serialize_integration(integration))


@tool_execution
def update_integration(
    ctx: ToolContext,
    integration_id: Annotated[int, Field(ge=1)],
    name: Annotated[str, Field(min_length=1, max_length=255)],
) -> dict[str, Any]:
    """Rename an integration."""

    with transaction.atomic():
        integration = _get_integration(ctx, integration_id)
        updated = action_type_registry.get_by_type(UpdateIntegrationActionType).do(
            ctx.user, integration, name=name
        )
    return plain(_serialize_integration(updated))


@tool_execution
def delete_integration(
    ctx: ToolContext, integration_id: Annotated[int, Field(ge=1)]
) -> dict[str, Any]:
    """Move an integration to the trash. Things that use it stop working."""

    with transaction.atomic():
        integration = _get_integration(ctx, integration_id)
        action_type_registry.get_by_type(DeleteIntegrationActionType).do(
            ctx.user, integration
        )
    return {"deleted": True, "integration_id": integration_id}


def _serialize_notification(recipient) -> dict[str, Any]:
    notification = recipient.notification
    sender = notification.sender
    return {
        "id": notification.id,
        "type": notification.type,
        "read": recipient.read,
        "created_on": notification.created_on,
        "sender": sender.first_name if sender else None,
        "data": notification.data,
    }


@tool_execution
def list_notifications(
    ctx: ToolContext,
    unread_only: bool = False,
    page: Page = 1,
    size: PageSize = 25,
) -> dict[str, Any]:
    """List your notifications in this workspace, newest first."""

    queryset = NotificationHandler.list_notifications(ctx.user, ctx.workspace)
    if unread_only:
        queryset = queryset.filter(read=False)
    queryset = queryset.order_by("-created_on", "-id")
    return paginate(
        queryset, page, size, lambda rows: [_serialize_notification(r) for r in rows]
    )


@tool_execution
def mark_notifications_read(
    ctx: ToolContext,
    notification_ids: Annotated[
        list[int] | None,
        Field(description="The notifications to mark as read, all when empty."),
    ] = None,
) -> dict[str, Any]:
    """Mark notifications of this workspace as read, all of them when none is given."""

    if not notification_ids:
        NotificationHandler.mark_all_notifications_as_read(ctx.user, ctx.workspace)
        return {"marked_read": "all"}
    allowed = {
        r.notification_id: r
        for r in NotificationHandler.list_notifications(ctx.user, ctx.workspace)
    }
    with translate_errors({NotificationDoesNotExist: "Notification not found."}):
        for notification_id in notification_ids:
            if notification_id not in allowed:
                raise ToolFailedError(f"Notification {notification_id} not found.")
            NotificationHandler.mark_notification_as_read(
                ctx.user,
                NotificationHandler.get_notification_by_id(ctx.user, notification_id),
            )
    return {"marked_read": notification_ids}
