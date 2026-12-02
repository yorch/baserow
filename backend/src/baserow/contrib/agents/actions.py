from dataclasses import dataclass

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from baserow.contrib.agent.models import AgentApplication
from baserow.core.action.registries import (
    ActionScopeStr,
    ActionType,
    ActionTypeDescription,
)
from baserow.core.action.scopes import ApplicationActionScopeType

from .participation import AgentParticipationService
from .signals import agent_participation_rule_updated


class UpdateAgentParticipationRuleActionType(ActionType):
    """Edit a participation rule of an agent; logged but not undoable."""

    type = "update_agent_participation_rule"
    description = ActionTypeDescription(
        _("Update agent permission"),
        _('Agent "%(agent_name)s" (%(agent_id)s): "%(capability)s" set to "%(role)s"'),
    )

    @dataclass
    class Params:
        agent_id: int
        agent_name: str
        capability: str
        role: str
        user_ids: list[int]

    @classmethod
    def scope(cls, agent_id: int) -> ActionScopeStr:
        return ApplicationActionScopeType.value(agent_id)

    @classmethod
    @transaction.atomic
    def do(
        cls,
        user: AbstractUser,
        agent_id: int,
        capability: str,
        role: str,
        users: list[AbstractUser],
    ) -> AgentApplication:
        """
        :param user: Who performs the change.
        :param agent_id: Id of the agent to update.
        :param capability: `chat`, `approve` or `continue`.
        :param role: Role to apply to the capability.
        :param users: Users named when the role is custom.
        :return: The updated agent.
        """

        agent = AgentParticipationService().update_rule(
            user, agent_id, capability, role, users
        )
        cls.register_action(
            user,
            cls.Params(
                agent.id, agent.name, capability, role, [person.id for person in users]
            ),
            cls.scope(agent.id),
            agent.workspace,
        )
        agent_participation_rule_updated.send(cls, agent=agent, user=user)
        return agent
