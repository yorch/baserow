from django.db import transaction
from django.dispatch import Signal, receiver

from baserow.core.models import WorkspaceUser

field_permissions_updated = Signal()
"""Sent with `user`, `workspace`, `field`, `role` and `allow_in_forms`."""


@receiver(field_permissions_updated)
def broadcast_field_permissions_updated(
    sender, user, workspace, field, role, allow_in_forms, **kwargs
):
    """Tells every member of the workspace that the field's permissions changed."""

    from baserow.ws.tasks import broadcast_to_users

    user_ids = list(
        WorkspaceUser.objects.filter(workspace=workspace).values_list(
            "user_id", flat=True
        )
    )
    payload = {
        "type": "field_permissions_updated",
        "workspace_id": workspace.id,
        "field_id": field.id,
        "role": role,
        "allow_in_forms": allow_in_forms,
    }
    web_socket_id = getattr(user, "web_socket_id", None)
    transaction.on_commit(
        lambda: broadcast_to_users.delay(user_ids, payload, web_socket_id)
    )
