from django.db.models.signals import pre_delete
from django.dispatch import receiver

from baserow.core.signals import workspace_user_deleted
from baserow.core.user.signals import user_password_changed


@receiver(workspace_user_deleted)
def revoke_mcp_grants_of_removed_workspace_user(sender, workspace_user, **kwargs):
    from baserow.core.mcp.handler import MCPEndpointHandler

    MCPEndpointHandler().revoke_workspace_grants(
        workspace_user.user_id, workspace_user.workspace_id
    )


@receiver(pre_delete, sender="core.MCPEndpoint")
def revoke_tokens_of_deleted_mcp_endpoint(sender, instance, **kwargs):
    """
    Revokes a grant's tokens however it's deleted, including through a cascade
    when its workspace or user is deleted. The tokens only reference the grant in
    their scope, so nothing would delete them otherwise.
    """

    from baserow.core.mcp.oauth.tokens import revoke_endpoint_tokens

    revoke_endpoint_tokens(instance)


@receiver(user_password_changed)
def revoke_oauth_tokens_on_password_change(sender, user, **kwargs):
    """
    A password change or reset ends the user's browser sessions, so it signs the
    OAuth apps out too. Endpoint keys are left alone.
    """

    from baserow.core.mcp.oauth.tokens import revoke_user_tokens

    revoke_user_tokens(user)


@receiver(pre_delete, sender="core.Workspace")
def delete_mcp_endpoints_of_deleted_workspace(sender, instance, **kwargs):
    """
    Deletes the endpoints of the workspace before it. The workspace column is nullable
    for the staff-scoped endpoints, so Django doesn't order the cascade for it: the
    workspace row could otherwise be deleted while an endpoint still references it.
    Deleting through the queryset revokes the tokens of every grant, see above.
    """

    from baserow.core.mcp.models import MCPEndpoint

    MCPEndpoint.objects_and_trash.filter(workspace_id=instance.pk).delete()
