import pytest

from baserow.contrib.agent.operations import (
    ContinueAgentTriggeredConversationOperationType,
    CreateAgentMessageOperationType,
)
from baserow.contrib.agents.models import AgentParticipationRule
from baserow.contrib.agents.participation import AgentParticipationHandler
from baserow.contrib.rbac.teams import SubjectReference, TeamHandler
from baserow.core.handler import CoreHandler
from baserow.core.registries import permission_manager_type_registry

from tests.baserow.contrib.rbac.helpers import set_workspace_role


@pytest.fixture
def agent(configured_agent, api_user):
    return configured_agent(user=api_user)


@pytest.fixture
def member(data_fixture, agent):
    user = data_fixture.create_user(first_name="Mia")
    data_fixture.create_user_workspace(
        workspace=agent.workspace, user=user, permissions="MEMBER"
    )
    return user


@pytest.fixture
def other_member(data_fixture, agent):
    user = data_fixture.create_user(first_name="Otto")
    data_fixture.create_user_workspace(
        workspace=agent.workspace, user=user, permissions="MEMBER"
    )
    return user


def allowed(user, operation, agent) -> bool:
    return CoreHandler().check_permissions(
        user,
        operation.type,
        workspace=agent.workspace,
        context=agent,
        raise_permission_exceptions=False,
    )


def _rule(agent, capability, role, users=()):
    rule = AgentParticipationRule.objects.create(
        agent=agent, capability=capability, role=role
    )
    rule.users.set(users)
    return rule


@pytest.mark.django_db
def test_a_continue_rule_does_not_override_the_role(agent, member):
    _rule(agent, "continue", "EDITOR")
    set_workspace_role(agent.workspace, member, "EDITOR")
    assert allowed(member, ContinueAgentTriggeredConversationOperationType, agent)

    # The rule lets members continue, but a viewer may not take part at all.
    set_workspace_role(agent.workspace, member, "VIEWER")
    assert not allowed(member, CreateAgentMessageOperationType, agent)
    assert not allowed(member, ContinueAgentTriggeredConversationOperationType, agent)

    set_workspace_role(agent.workspace, member, "NO_ACCESS")
    assert not allowed(member, ContinueAgentTriggeredConversationOperationType, agent)


@pytest.mark.django_db
def test_a_custom_continue_rule_does_not_override_the_role(
    agent, member, other_member
):
    _rule(agent, "continue", "CUSTOM", [member])
    set_workspace_role(agent.workspace, member, "VIEWER")

    assert not allowed(member, ContinueAgentTriggeredConversationOperationType, agent)
    assert not allowed(
        other_member, ContinueAgentTriggeredConversationOperationType, agent
    )


@pytest.mark.django_db
def test_the_permissions_object_follows_the_role(agent, member):
    _rule(agent, "continue", "EDITOR")
    manager = permission_manager_type_registry.get("agent_participation")
    operation = ContinueAgentTriggeredConversationOperationType.type

    set_workspace_role(agent.workspace, member, "EDITOR")
    allowed_for_editor = manager.get_permissions_object(member, agent.workspace)
    assert allowed_for_editor["allowed"][operation] == [agent.id]

    set_workspace_role(agent.workspace, member, "VIEWER")
    allowed_for_viewer = manager.get_permissions_object(member, agent.workspace)
    assert allowed_for_viewer["allowed"][operation] == []


@pytest.mark.django_db
def test_admin_rules_resolve_the_admin_role_through_rbac(
    agent, member, other_member
):
    _rule(agent, "chat", "ADMIN")
    set_workspace_role(agent.workspace, member, "NO_ROLE_LOW_PRIORITY")
    set_workspace_role(agent.workspace, other_member, "EDITOR")

    # An editor is refused by the rule, an admin team gives its members the role.
    assert not allowed(other_member, CreateAgentMessageOperationType, agent)
    assert not allowed(member, CreateAgentMessageOperationType, agent)

    TeamHandler().create_team(
        agent.workspace.workspaceuser_set.get(permissions="ADMIN").user,
        agent.workspace,
        "Admins",
        default_role_uid="ADMIN",
        subjects=[SubjectReference("auth.User", member.id)],
    )
    from baserow.contrib.rbac.resolution import clear_resolution_cache

    clear_resolution_cache()
    assert allowed(member, CreateAgentMessageOperationType, agent)
    assert not allowed(other_member, CreateAgentMessageOperationType, agent)


@pytest.mark.django_db
def test_defaults_are_unchanged(agent, member):
    assert AgentParticipationHandler().get_default_role("continue") == "NOBODY"
    assert not allowed(member, ContinueAgentTriggeredConversationOperationType, agent)
