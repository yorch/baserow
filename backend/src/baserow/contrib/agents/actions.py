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
    """Changes who takes part in an agent. Recorded for the audit log, not undone."""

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
        :param user: The user changing the rule.
        :param agent_id: The id of the agent.
        :param capability: `chat`, `approve` or `continue`.
        :param role: The role to set.
        :param users: The people a custom rule names.
        :return: The agent.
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
