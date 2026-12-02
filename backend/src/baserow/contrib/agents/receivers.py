from django.db import transaction
from django.dispatch import receiver

from baserow.contrib.agent.models import AgentApplication
from baserow.core.models import WorkspaceUser
from baserow.core.signals import (
    application_pending_count_updated,
    workspace_user_deleted,
)
from baserow.ws.tasks import broadcast_to_users

from .models import AgentParticipationRule
from .signals import agent_participation_rule_updated


@receiver(agent_participation_rule_updated)
def broadcast_participation_update(
    sender, agent: AgentApplication, user=None, **kwargs
) -> None:
    """
    Tell every member of the workspace to read their permissions again, and update
    the counts of what waits for them, once the rule is committed.

    :param sender: The sender of the signal.
    :param agent: The agent whose rules changed.
    :param user: The user who changed them.
    """

    workspace_id = agent.workspace_id
    user_ids = list(
        WorkspaceUser.objects.filter(workspace_id=workspace_id).values_list(
            "user_id", flat=True
        )
    )
    transaction.on_commit(
        lambda: broadcast_to_users.delay(
            user_ids,
            {"type": "permissions_updated", "workspace_id": workspace_id},
            getattr(user, "web_socket_id", None),
        )
    )
    application_pending_count_updated.send(sender, application=agent, user_ids=None)


@receiver(workspace_user_deleted)
def remove_user_from_rules(sender, workspace_user: WorkspaceUser, **kwargs) -> None:
    """
    A member that left the workspace can't be named by the rules of its agents.

    :param sender: The sender of the signal.
    :param workspace_user: The membership that was deleted.
    """

    through = AgentParticipationRule.users.through
    through.objects.filter(
        user_id=workspace_user.user_id,
        agentparticipationrule__agent__workspace_id=workspace_user.workspace_id,
    ).delete()
