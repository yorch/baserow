from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from baserow.contrib.agent.models import AgentApplication
from baserow.contrib.agent.operations import (
    ReadAgentConfigurationOperationType,
)
from baserow.contrib.agent.service import AgentService
from baserow.core.models import WorkspaceUser
from baserow.core.operations import UpdateApplicationOperationType

from .constants import (
    CAPABILITY_APPROVE,
    CAPABILITY_CHAT,
    CAPABILITY_CONTINUE,
    DEFAULT_ROLES,
    ROLE_ADMIN,
    ROLE_CUSTOM,
    ROLE_EDITOR,
    ROLE_NOBODY,
    ROLES,
)
from .exceptions import (
    AgentParticipationInvalid,
    AgentRuleLeavesNoApprover,
    UnknownAgentCapability,
)
from .models import AgentParticipationRule

# The operations each capability decides.
CAPABILITY_OPERATIONS = {
    CAPABILITY_CHAT: (
        "agent_application.create_conversation",
        "agent_application.create_message",
    ),
    CAPABILITY_APPROVE: ("agent_application.approve_tool_calls",),
    CAPABILITY_CONTINUE: ("agent_application.continue_triggered_conversation",),
}
OPERATION_CAPABILITY = {
    operation: capability
    for capability, operations in CAPABILITY_OPERATIONS.items()
    for operation in operations
}
ROLES_PER_CAPABILITY = {
    CAPABILITY_CHAT: ROLES,
    CAPABILITY_APPROVE: (ROLE_EDITOR, ROLE_ADMIN, ROLE_CUSTOM),
    CAPABILITY_CONTINUE: ROLES,
}


class AgentParticipationHandler:
    """Stores and validates agent participation rules; callers check access."""

    def get_default_role(self, capability: str) -> str:
        """
        :param capability: One of `chat`, `approve` or `continue`.
        :return: The role in force when the agent has no stored rule for it.
        """

        return DEFAULT_ROLES[capability]

    def list_rules(self, agent: AgentApplication) -> dict[str, AgentParticipationRule]:
        """
        :param agent: The agent to look at.
        :return: Stored rules keyed by capability; unruled capabilities are absent.
        """

        rules = AgentParticipationRule.objects.filter(agent=agent).prefetch_related(
            "users"
        )
        return {rule.capability: rule for rule in rules}

    def get_rule_users(self, rule: AgentParticipationRule) -> list[AbstractUser]:
        """
        :param rule: A participation rule.
        :return: The users attached to the rule, ordered by first name.
        """

        return sorted(rule.users.all(), key=lambda user: (user.first_name, user.id))

    def validate_capability(self, capability: str) -> None:
        """
        :raises UnknownAgentCapability: If the value is not a known capability.
        """

        if capability not in DEFAULT_ROLES:
            raise UnknownAgentCapability(capability)

    def validate_rule(
        self,
        agent: AgentApplication,
        capability: str,
        role: str,
        users: list[AbstractUser],
    ) -> None:
        """
        :param agent: The agent.
        :param capability: The capability the rule decides.
        :param role: The role the rule sets.
        :param users: The people a custom rule names.
        :raises AgentParticipationInvalid: When the role isn't offered for the
            capability, a custom rule names nobody, another rule names someone,
            or someone isn't a person in the agent's workspace.
        :raises AgentRuleLeavesNoApprover: When nobody could approve tool calls.
        """

        if role not in ROLES_PER_CAPABILITY[capability]:
            if role == ROLE_NOBODY and capability == CAPABILITY_APPROVE:
                raise AgentRuleLeavesNoApprover
            raise AgentParticipationInvalid("role", "Choose a role that is offered.")
        if (role == ROLE_CUSTOM) != bool(users):
            raise AgentParticipationInvalid(
                "subjects", "Choose people for a custom rule."
            )
        member_ids = set(
            WorkspaceUser.objects.filter(
                workspace_id=agent.workspace_id, user_id__in=[u.id for u in users]
            ).values_list("user_id", flat=True)
        )
        if any(user.id not in member_ids for user in users):
            raise AgentParticipationInvalid(
                "subjects", "Choose people in this workspace."
            )

    @transaction.atomic
    def update_rule(
        self,
        agent: AgentApplication,
        capability: str,
        role: str,
        users: list[AbstractUser],
    ) -> AgentParticipationRule | None:
        """
        Overwrite the rule of one capability; choosing the default role drops it.

        :param agent: The agent, locked by the caller.
        :param capability: The capability to change.
        :param role: The new role.
        :param users: The people a custom rule names.
        :raises AgentParticipationInvalid: When the rule is refused.
        :raises AgentRuleLeavesNoApprover: When nobody could approve.
        :return: The saved rule, or None when it went back to the default.
        """

        self.validate_rule(agent, capability, role, users)
        if role == self.get_default_role(capability):
            AgentParticipationRule.objects.filter(
                agent=agent, capability=capability
            ).delete()
            return None
        rule, _ = AgentParticipationRule.objects.update_or_create(
            agent=agent, capability=capability, defaults={"role": role}
        )
        rule.users.set(users)
        if capability == CAPABILITY_APPROVE:
            self.require_approver(agent, rule)
        return rule

    def require_approver(
        self, agent: AgentApplication, rule: AgentParticipationRule
    ) -> None:
        """
        :param agent: The agent.
        :param rule: The saved rule of the approve capability.
        :raises AgentRuleLeavesNoApprover: When a custom rule names nobody who may
            read the agent's conversations and approve once it is in force.
        """

        if rule.role != ROLE_CUSTOM:
            return
        users = list(rule.users.all())
        if not AgentService().filter_approvers(agent, users):
            raise AgentRuleLeavesNoApprover


class AgentParticipationService:
    """Participation use cases for users allowed to modify the agent."""

    def __init__(self) -> None:
        self.handler = AgentParticipationHandler()
        self.agent_service = AgentService()

    def get_rules(self, user: AbstractUser, agent_id: int) -> dict[str, Any]:
        """
        :param user: The user reading the rules.
        :param agent_id: The id of the agent.
        :raises PermissionException: When the user may not read the configuration.
        :return: For each capability, the effective role and the users named.
        """

        agent = self.agent_service.get_authorized_agent(
            user, agent_id, ReadAgentConfigurationOperationType.type
        )
        return self.describe(agent)

    def describe(self, agent: AgentApplication) -> dict[str, Any]:
        """
        :param agent: The agent.
        :return: A mapping per capability holding its role and users, with defaults
            applied where no rule exists.
        """

        rules = self.handler.list_rules(agent)
        return {
            capability: {
                "role": rules[capability].role
                if capability in rules
                else self.handler.get_default_role(capability),
                "users": self.handler.get_rule_users(rules[capability])
                if capability in rules
                else [],
            }
            for capability in DEFAULT_ROLES
        }

    @transaction.atomic
    def update_rule(
        self,
        user: AbstractUser,
        agent_id: int,
        capability: str,
        role: str,
        users: list[AbstractUser],
    ) -> AgentApplication:
        """
        :param user: The user changing the rule.
        :param agent_id: The id of the agent.
        :param capability: The capability to change.
        :param role: The new role.
        :param users: The people a custom rule names.
        :raises PermissionException: When the user may not update the agent and
            read its configuration.
        :raises UnknownAgentCapability: When the capability doesn't exist.
        :raises AgentParticipationInvalid: When the rule is refused.
        :raises AgentRuleLeavesNoApprover: When nobody could approve.
        :return: The agent.
        """

        agent = self.agent_service.get_authorized_agent(
            user,
            agent_id,
            UpdateApplicationOperationType.type,
            ReadAgentConfigurationOperationType.type,
        )
        self.handler.validate_capability(capability)
        # Serialise edits per agent: concurrent saves must not both pass the
        # approver check and end up with nobody able to approve.
        AgentApplication.objects.select_for_update(of=("self",)).get(id=agent.id)
        self.handler.update_rule(agent, capability, role, users)
        return agent
