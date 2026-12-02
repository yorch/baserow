from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from baserow.core.models import (
    Application,
    User,
    Workspace,
    WorkspaceInvitationLink,
    WorkspaceUser,
)
from baserow.core.signals import (
    permissions_updated,
    workspace_invitation_accepted,
    workspace_user_added,
    workspace_user_updated,
)

from .constants import (
    NO_ACCESS_ROLE_UID,
    NO_ROLE_LOW_PRIORITY_ROLE_UID,
)
from .models import (
    RoleAssignment,
    Team,
    TeamSubject,
    WorkspaceScopedInvitation,
)
from .resolution import clear_resolution_cache
from .signals import (
    role_assignment_created,
    role_assignment_deleted,
    role_assignment_updated,
    team_deleted,
    team_restored,
    team_subject_created,
    team_subject_deleted,
    team_updated,
)


def _users_of_subject(subject):
    from baserow.core.registries import subject_type_registry

    subject_type = subject_type_registry.get_by_model(subject)
    return subject_type.get_users_included_in_subject(subject)


@receiver(permissions_updated)
def broadcast_permissions_updated(sender, subject, workspace, **kwargs):
    """Tells the clients of the people concerned to fetch their permissions again."""

    from baserow.ws.tasks import broadcast_to_users

    clear_resolution_cache()
    user_ids = [user.id for user in _users_of_subject(subject)]
    if not user_ids:
        return
    payload = {"type": "permissions_updated", "workspace_id": workspace.id}
    transaction.on_commit(lambda: broadcast_to_users.delay(user_ids, payload))


def _send_permissions_updated(sender, subject, workspace):
    permissions_updated.send(sender, subject=subject, workspace=workspace)


@receiver(role_assignment_created)
@receiver(role_assignment_updated)
def role_assignment_changed(sender, role_assignment, subject, workspace, **kwargs):
    _send_permissions_updated(sender, subject, workspace)
    role_uid = role_assignment.role.uid
    if role_uid in (NO_ACCESS_ROLE_UID, NO_ROLE_LOW_PRIORITY_ROLE_UID):
        _unsubscribe_from_tables(subject, role_assignment, workspace)


@receiver(role_assignment_deleted)
def role_assignment_removed(sender, role_assignment, subject, workspace, **kwargs):
    _send_permissions_updated(sender, subject, workspace)
    _unsubscribe_from_tables(subject, role_assignment, workspace)


def _unsubscribe_from_tables(subject, role_assignment, workspace) -> None:
    from baserow.core.registries import object_scope_type_registry

    from .resolution import get_key_type
    from .tasks import unsubscribe_subject_from_tables_currently_subscribed_to_task

    scope_type_name = get_key_type(
        object_scope_type_registry.get_by_model(
            role_assignment.scope_type.model_class()
        )
    )
    from baserow.core.registries import subject_type_registry

    subject_type_name = subject_type_registry.get_by_model(subject).type
    transaction.on_commit(
        lambda: unsubscribe_subject_from_tables_currently_subscribed_to_task.delay(
            subject.id,
            subject_type_name,
            role_assignment.scope_id,
            scope_type_name,
            workspace.id,
        )
    )


@receiver(workspace_user_updated)
def workspace_role_changed(sender, workspace_user, permissions_before=None, **kwargs):
    clear_resolution_cache()
    if permissions_before is None or permissions_before == workspace_user.permissions:
        return
    _send_permissions_updated(sender, workspace_user.user, workspace_user.workspace)
    if workspace_user.permissions in (
        NO_ACCESS_ROLE_UID,
        NO_ROLE_LOW_PRIORITY_ROLE_UID,
    ):
        from .tasks import unsubscribe_subject_from_tables_currently_subscribed_to_task

        user_id = workspace_user.user_id
        workspace_id = workspace_user.workspace_id
        transaction.on_commit(
            lambda: unsubscribe_subject_from_tables_currently_subscribed_to_task.delay(
                user_id, "auth.User", workspace_id, "workspace", workspace_id
            )
        )


@receiver(workspace_user_added)
def clear_cache_when_member_added(sender, **kwargs):
    clear_resolution_cache()


@receiver(team_deleted)
def team_deleted_receiver(sender, team, **kwargs):
    _send_permissions_updated(sender, team, team.workspace)
    from .tasks import unsubscribe_subject_from_tables_currently_subscribed_to_task

    team_id = team.id
    workspace_id = team.workspace_id
    transaction.on_commit(
        lambda: unsubscribe_subject_from_tables_currently_subscribed_to_task.delay(
            team_id, "baserow_enterprise.Team", workspace_id, "workspace", workspace_id
        )
    )


@receiver(team_restored)
@receiver(team_updated)
@receiver(team_subject_created)
@receiver(team_subject_deleted)
def team_changed(sender, team=None, team_subject=None, **kwargs):
    team = team or team_subject.team
    _send_permissions_updated(sender, team, team.workspace)


@receiver(workspace_invitation_accepted)
def apply_invitation(sender, invitation, user, **kwargs):
    from .scoped import ScopedInvitationHandler
    from .teams import TeamHandler

    ScopedInvitationHandler().assign_scoped_invitation_roles(invitation, user)
    TeamHandler().add_accepted_invitation_members(invitation, user)
    clear_resolution_cache()


# ---------------------------------------------------------------------------------
# Cleanup: the generic foreign keys of the assignments have no database cascade.


def delete_assignments_of_subject(sender, instance, **kwargs):
    content_type = ContentType.objects.get_for_model(sender, for_concrete_model=True)
    RoleAssignment.objects.filter(
        subject_type=content_type, subject_id=instance.id
    ).delete()
    if isinstance(instance, User):
        TeamSubject.objects_and_trash.filter(
            subject_type=content_type, subject_id=instance.id
        ).delete()
    clear_resolution_cache()


def delete_data_of_scope(sender, instance, **kwargs):
    from baserow.core.registries import object_scope_type_registry

    from .resolution import get_key_type

    try:
        key_type = get_key_type(object_scope_type_registry.get_by_model(instance))
    except Exception:  # noqa: BLE001
        return
    model_class = object_scope_type_registry.get(key_type).model_class
    content_type = ContentType.objects.get_for_model(model_class)
    RoleAssignment.objects.filter(
        scope_type=content_type, scope_id=instance.id
    ).delete()
    WorkspaceScopedInvitation.objects.filter(
        scope_type=content_type, scope_id=instance.id
    ).delete()
    WorkspaceInvitationLink.objects.filter(
        scope_type=content_type, scope_id=instance.id
    ).delete()
    clear_resolution_cache()


@receiver(post_delete, sender=WorkspaceUser)
def delete_data_of_leaving_member(sender, instance, **kwargs):
    user_type = ContentType.objects.get_for_model(User)
    RoleAssignment.objects.filter(
        workspace_id=instance.workspace_id,
        subject_type=user_type,
        subject_id=instance.user_id,
    ).delete()
    TeamSubject.objects_and_trash.filter(
        team__workspace_id=instance.workspace_id,
        subject_type=user_type,
        subject_id=instance.user_id,
    ).delete()
    clear_resolution_cache()


def connect_cleanup_receivers() -> None:
    """Connects the cleanup of the assignments to every subject and scope model."""

    from baserow.contrib.database.table.models import Table
    from baserow.contrib.database.views.models import View

    for model_class in (User, Team):
        post_delete.connect(
            delete_assignments_of_subject,
            sender=model_class,
            dispatch_uid=f"rbac_subject_cleanup_{model_class.__name__}",
        )
    for model_class in (Application, Table, View, Workspace):
        post_delete.connect(
            delete_data_of_scope,
            sender=model_class,
            dispatch_uid=f"rbac_scope_cleanup_{model_class.__name__}",
        )
    post_save.connect(
        _clear_cache_on_team_membership,
        sender=TeamSubject,
        dispatch_uid="rbac_team_subject_saved",
    )
    post_delete.connect(
        _clear_cache_on_team_membership,
        sender=TeamSubject,
        dispatch_uid="rbac_team_subject_deleted",
    )
    post_save.connect(
        _clear_cache_on_team_membership,
        sender=Team,
        dispatch_uid="rbac_team_saved",
    )
    post_delete.connect(
        _clear_cache_on_team_membership,
        sender=Team,
        dispatch_uid="rbac_team_deleted",
    )
    post_delete.connect(
        _clear_cache_on_team_membership,
        sender=WorkspaceUser,
        dispatch_uid="rbac_workspace_user_deleted_cache",
    )


def _clear_cache_on_team_membership(sender, **kwargs):
    clear_resolution_cache()
