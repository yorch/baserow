from collections import defaultdict
from typing import Optional

from baserow.contrib.agent.operations import (
    ContinueAgentTriggeredConversationOperationType,
)
from baserow.contrib.agent.permission_manager import (
    AgentParticipationPermissionManagerType as CoreAgentParticipationPermissionManagerType,
)
from baserow.core.exceptions import PermissionDenied
from baserow.core.models import Workspace
from baserow.core.types import Actor, PermissionCheck

from .constants import (
    CAPABILITY_CONTINUE,
    DEFAULT_ROLES,
    ROLE_ADMIN,
    ROLE_CUSTOM,
    ROLE_EDITOR,
)
from .models import AgentParticipationRule
from .participation import CAPABILITY_OPERATIONS, OPERATION_CAPABILITY
from .rbac_bridge import get_admin_flags, get_participation_decisions

CONTINUE_OPERATION = ContinueAgentTriggeredConversationOperationType.type


class AgentParticipationPermissionManagerType(
    CoreAgentParticipationPermissionManagerType
):
    """
    Applies the participation rules of an agent. A rule of `chat` or `approve` only
    narrows who may do it; the later managers still decide the rest. A rule of
    `continue` is what grants it, since nobody may without one, but only to those
    whose role (own or through a team) also lets them take part in the agent.
    """

    def check_multiple_permissions(
        self,
        checks: list[PermissionCheck],
        workspace: Optional[Workspace] = None,
        include_trash: bool = False,
    ) -> dict[PermissionCheck, bool | PermissionDenied]:
        """
        :param checks: The checks to decide.
        :param workspace: The workspace of the checks.
        :param include_trash: Unused, nothing is looked up that was trashed.
        :return: A decision for each check of the four operations the rules cover.
        """

        relevant = [
            check
            for check in checks
            if check.operation_name in OPERATION_CAPABILITY
            and check.context is not None
        ]
        if not relevant:
            return {}
        agent_ids = {check.context.id for check in relevant}
        rules = {
            (rule.agent_id, rule.capability): rule
            for rule in AgentParticipationRule.objects.filter(
                agent_id__in=agent_ids
            ).prefetch_related("users")
        }
        # Role of the actors in the workspaces of the agents, read once.
        admin_by_user = get_admin_flags(
            {check.actor.id for check in relevant},
            {check.context.workspace_id for check in relevant},
        )
        result: dict[PermissionCheck, bool | PermissionDenied] = {}
        unruled_continues = []
        granted_continues = []
        for check in relevant:
            capability = OPERATION_CAPABILITY[check.operation_name]
            rule = rules.get((check.context.id, capability))
            if capability == CAPABILITY_CONTINUE and rule is None:
                unruled_continues.append(check)
                continue
            passes = self._passes(
                capability,
                rule,
                check.actor.id,
                admin_by_user.get((check.context.workspace_id, check.actor.id)),
            )
            if not passes:
                result[check] = PermissionDenied()
            elif capability == CAPABILITY_CONTINUE:
                granted_continues.append(check)
        # A rule that lets someone continue doesn't override their role.
        role_decisions = get_participation_decisions(granted_continues, workspace)
        for check in granted_continues:
            result[check] = (
                True if role_decisions.get(check) else PermissionDenied(check.actor)
            )
        # Without a rule, continuing is left to what the core manager decides.
        result.update(
            super().check_multiple_permissions(
                unruled_continues, workspace, include_trash
            )
        )
        return result

    def _passes(
        self,
        capability: str,
        rule: AgentParticipationRule | None,
        user_id: int,
        is_admin: bool | None,
    ) -> bool:
        """
        :param capability: The capability asked for.
        :param rule: The agent's rule for it, if it has one.
        :param user_id: The id of the actor.
        :param is_admin: Whether the actor is an admin of the workspace, or None
            when they aren't a member.
        :return: Whether the rule, or the default without one, lets the actor in.
        """

        if is_admin is None:
            return False
        role = rule.role if rule else DEFAULT_ROLES[capability]
        if role == ROLE_EDITOR:
            return True
        if role == ROLE_ADMIN:
            return is_admin
        if role == ROLE_CUSTOM and rule is not None:
            return any(user.id == user_id for user in rule.users.all())
        return False

    def get_permissions_object(
        self, actor: Actor, workspace: Optional[Workspace] = None
    ) -> Optional[dict[str, dict[str, list[int]]]]:
        """
        :param actor: The actor to describe permissions for.
        :param workspace: The workspace of the agents.
        :return: `{"denied": {operation: [agent ids]}, "allowed": {operation:
            [agent ids]}}` for the agents of the workspace with a rule, or None
            without a workspace.
        """

        if workspace is None:
            return None
        is_admin = get_admin_flags([actor.id], [workspace.id]).get(
            (workspace.id, actor.id)
        )
        denied: dict[str, list[int]] = defaultdict(list)
        allowed: dict[str, list[int]] = {CONTINUE_OPERATION: []}
        if is_admin is None:
            return {"denied": {}, "allowed": allowed}
        rules = (
            AgentParticipationRule.objects.filter(
                agent__workspace=workspace, agent__trashed=False
            )
            .select_related("agent")
            .prefetch_related("users")
        )
        continue_rules = []
        for rule in rules:
            passes = self._passes(rule.capability, rule, actor.id, is_admin)
            if rule.capability == CAPABILITY_CONTINUE:
                if passes:
                    continue_rules.append(rule)
            elif not passes:
                for operation in CAPABILITY_OPERATIONS[rule.capability]:
                    denied[operation].append(rule.agent_id)
        checks = {
            PermissionCheck(actor, CONTINUE_OPERATION, rule.agent): rule
            for rule in continue_rules
        }
        decisions = get_participation_decisions(list(checks), workspace)
        for check, rule in checks.items():
            if decisions.get(check):
                allowed[CONTINUE_OPERATION].append(rule.agent_id)
        return {"denied": dict(denied), "allowed": allowed}
