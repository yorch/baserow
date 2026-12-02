from django.dispatch import receiver

from baserow.core.action.signals import action_done

from .handler import AuditLogHandler


@receiver(action_done, dispatch_uid="access_security_audit_log_entry")
def create_audit_log_entry(
    sender,
    user,
    action_type,
    action_params,
    action_timestamp,
    action_command_type,
    workspace=None,
    action_uuid=None,
    **kwargs,
):
    """
    Stores every action as it happens. It's synchronous, so the entry is part of the
    transaction of the action and can't be lost or outlive it.
    """

    AuditLogHandler.create_entry(
        user,
        action_type,
        action_params,
        action_timestamp,
        action_command_type,
        workspace,
        action_uuid,
    )
