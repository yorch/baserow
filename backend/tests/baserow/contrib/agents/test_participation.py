from django.urls import reverse

import pytest

from baserow.contrib.agent.models import AgentApplication
from baserow.contrib.agent.operations import (
    ApproveAgentToolCallsOperationType,
    ContinueAgentTriggeredConversationOperationType,
    CreateAgentConversationOperationType,
    CreateAgentMessageOperationType,
    ReadAgentConversationsOperationType,
)
from baserow.contrib.agents.models import AgentParticipationRule
from baserow.core.action.registries import action_type_registry
from baserow.core.handler import CoreHandler
from baserow.core.models import WorkspaceUser
from baserow.core.registries import ImportExportConfig, permission_manager_type_registry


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


def permissions_url(agent, capability=None, options=False):
    if options:
        return reverse("api:agent_permissions:options", kwargs={"agent_id": agent.id})
    if capability is None:
        return reverse("api:agent_permissions:list", kwargs={"agent_id": agent.id})
    return reverse(
        "api:agent_permissions:rule",
        kwargs={"agent_id": agent.id, "capability": capability},
    )


def allowed(user, operation, agent) -> bool:
    return CoreHandler().check_permissions(
        user,
        operation.type,
        workspace=agent.workspace,
        context=agent,
        raise_permission_exceptions=False,
    )


def subject(user):
    return {"subject_type": "auth.User", "subject_id": user.id}


@pytest.mark.django_db
def test_the_manager_replaces_the_core_one_and_runs_before_basic():
    manager = permission_manager_type_registry.get("agent_participation")

    assert type(manager).__module__ == "baserow.contrib.agents.permission_manager"


@pytest.mark.django_db
def test_defaults(api_client, agent):
    response = api_client.get(permissions_url(agent))

    assert response.status_code == 200
    assert response.json() == {
        "chat": {"role": "EDITOR", "subjects": []},
        "approve": {"role": "EDITOR", "subjects": []},
        "continue": {"role": "NOBODY", "subjects": []},
    }


@pytest.mark.django_db
def test_without_rules_members_chat_and_approve_but_cannot_continue(
    agent, member, api_user
):
    for user in (member, api_user):
        assert allowed(user, CreateAgentConversationOperationType, agent)
        assert allowed(user, CreateAgentMessageOperationType, agent)
        assert allowed(user, ApproveAgentToolCallsOperationType, agent)
        assert not allowed(user, ContinueAgentTriggeredConversationOperationType, agent)


@pytest.mark.django_db
def test_admin_role_narrows_chat_to_admins(api_client, agent, member, api_user):
    response = api_client.put(permissions_url(agent, "chat"), {"role": "ADMIN"})

    assert response.status_code == 200, response.json()
    assert response.json() == {"role": "ADMIN", "subjects": []}
    assert allowed(api_user, CreateAgentMessageOperationType, agent)
    assert not allowed(member, CreateAgentMessageOperationType, agent)
    assert not allowed(member, CreateAgentConversationOperationType, agent)
    # Other operations are not touched.
    assert allowed(member, ReadAgentConversationsOperationType, agent)
    assert allowed(member, ApproveAgentToolCallsOperationType, agent)


@pytest.mark.django_db
def test_nobody_denies_everyone_to_chat(api_client, agent, api_user):
    api_client.put(permissions_url(agent, "chat"), {"role": "NOBODY"})

    assert not allowed(api_user, CreateAgentMessageOperationType, agent)


@pytest.mark.django_db
def test_custom_chat_rule_allows_only_the_named_people(
    api_client, agent, member, other_member, api_user
):
    response = api_client.put(
        permissions_url(agent, "chat"),
        {"role": "CUSTOM", "subjects": [subject(member)]},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["role"] == "CUSTOM"
    assert data["subjects"][0]["subject_id"] == member.id
    assert data["subjects"][0]["subject"]["name"] == "Mia"
    assert allowed(member, CreateAgentMessageOperationType, agent)
    assert not allowed(other_member, CreateAgentMessageOperationType, agent)
    assert not allowed(api_user, CreateAgentMessageOperationType, agent)


@pytest.mark.django_db
def test_a_rule_replaces_the_previous_subjects(api_client, agent, member, other_member):
    api_client.put(
        permissions_url(agent, "chat"),
        {"role": "CUSTOM", "subjects": [subject(member)]},
    )
    api_client.put(
        permissions_url(agent, "chat"),
        {"role": "CUSTOM", "subjects": [subject(other_member)]},
    )

    rule = AgentParticipationRule.objects.get(agent=agent, capability="chat")
    assert list(rule.users.values_list("id", flat=True)) == [other_member.id]


@pytest.mark.django_db
def test_continue_is_granted_only_by_a_rule(api_client, agent, member, api_user):
    assert not allowed(member, ContinueAgentTriggeredConversationOperationType, agent)

    api_client.put(permissions_url(agent, "continue"), {"role": "EDITOR"})
    assert allowed(member, ContinueAgentTriggeredConversationOperationType, agent)

    api_client.put(permissions_url(agent, "continue"), {"role": "ADMIN"})
    assert allowed(api_user, ContinueAgentTriggeredConversationOperationType, agent)
    assert not allowed(member, ContinueAgentTriggeredConversationOperationType, agent)


@pytest.mark.django_db
def test_continue_back_to_the_default_removes_the_rule(api_client, agent):
    api_client.put(permissions_url(agent, "continue"), {"role": "EDITOR"})
    response = api_client.put(permissions_url(agent, "continue"), {"role": "NOBODY"})

    assert response.json() == {"role": "NOBODY", "subjects": []}
    assert not AgentParticipationRule.objects.filter(agent=agent).exists()


@pytest.mark.django_db
def test_approve_cannot_be_nobody(api_client, agent):
    response = api_client.put(permissions_url(agent, "approve"), {"role": "NOBODY"})

    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_AGENT_RULE_LEAVES_NO_APPROVER"
    assert not AgentParticipationRule.objects.filter(agent=agent).exists()


@pytest.mark.django_db
def test_custom_approve_needs_a_person_who_can_approve(
    api_client, agent, member, mocker
):
    mocker.patch(
        "baserow.contrib.agents.participation.AgentService.filter_approvers",
        return_value=[],
    )

    response = api_client.put(
        permissions_url(agent, "approve"),
        {"role": "CUSTOM", "subjects": [subject(member)]},
    )

    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_AGENT_RULE_LEAVES_NO_APPROVER"
    # The refused rule isn't kept.
    assert not AgentParticipationRule.objects.filter(agent=agent).exists()


@pytest.mark.django_db
def test_custom_approve_with_a_capable_person(api_client, agent, member, other_member):
    response = api_client.put(
        permissions_url(agent, "approve"),
        {"role": "CUSTOM", "subjects": [subject(member)]},
    )

    assert response.status_code == 200
    assert allowed(member, ApproveAgentToolCallsOperationType, agent)
    assert not allowed(other_member, ApproveAgentToolCallsOperationType, agent)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "body,field",
    [
        ({"role": "CUSTOM"}, "subjects"),
        ({"role": "EDITOR", "subjects": "member"}, "subjects"),
        ({"role": "UNKNOWN"}, "role"),
    ],
)
def test_invalid_rules_are_refused(api_client, agent, member, body, field):
    if body.get("subjects") == "member":
        body = {"role": "EDITOR", "subjects": [subject(member)]}

    response = api_client.put(permissions_url(agent, "chat"), body)

    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"
    assert field in response.json()["detail"]


@pytest.mark.django_db
def test_people_outside_the_workspace_are_refused(api_client, agent, data_fixture):
    stranger = data_fixture.create_user()

    response = api_client.put(
        permissions_url(agent, "chat"),
        {"role": "CUSTOM", "subjects": [subject(stranger)]},
    )

    assert response.status_code == 400
    assert "subjects" in response.json()["detail"]
    missing = api_client.put(
        permissions_url(agent, "chat"),
        {
            "role": "CUSTOM",
            "subjects": [{"subject_type": "auth.User", "subject_id": 0}],
        },
    )
    assert missing.status_code == 400


@pytest.mark.django_db
def test_unknown_capability(api_client, agent):
    response = api_client.put(permissions_url(agent, "dance"), {"role": "EDITOR"})

    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"
    assert "capability" in response.json()["detail"]


@pytest.mark.django_db
def test_people_outside_the_workspace_cannot_read_or_change_the_rules(
    data_fixture, agent
):
    from rest_framework.test import APIClient

    _, token = data_fixture.create_user_and_token()
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"JWT {token}")

    read = client.get(permissions_url(agent))
    write = client.put(
        permissions_url(agent, "chat"), {"role": "NOBODY"}, format="json"
    )
    options = client.get(permissions_url(agent, options=True))

    assert read.status_code == 400 or read.status_code == 401
    assert write.status_code in (400, 401)
    assert options.status_code in (400, 401)
    assert not AgentParticipationRule.objects.exists()


@pytest.mark.django_db
def test_the_update_is_recorded_as_an_action(api_client, agent, member):
    from baserow.core.action.signals import action_done

    received = []

    def receiver(sender, **kwargs):
        received.append(kwargs)

    action_done.connect(receiver)
    try:
        api_client.put(
            permissions_url(agent, "chat"),
            {"role": "CUSTOM", "subjects": [subject(member)]},
        )
    finally:
        action_done.disconnect(receiver)

    assert action_type_registry.get("update_agent_participation_rule")
    assert len(received) == 1
    params = received[0]["action_params"]
    assert (params["capability"], params["role"]) == ("chat", "CUSTOM")
    assert params["user_ids"] == [member.id]
    assert (params["agent_id"], params["agent_name"]) == (agent.id, agent.name)


@pytest.mark.django_db
def test_options_lists_workspace_people_with_search_and_exclusions(
    api_client, agent, member, other_member, api_user, data_fixture
):
    data_fixture.create_user(first_name="Outsider")

    everyone = api_client.get(permissions_url(agent, options=True)).json()
    searched = api_client.get(
        permissions_url(agent, options=True), {"search": "otto"}
    ).json()
    excluded = api_client.get(
        permissions_url(agent, options=True),
        {"exclude_user_ids": f"{member.id},{other_member.id}"},
    ).json()

    assert everyone["count"] == 3
    names = [item["subject"]["name"] for item in everyone["results"]]
    assert "Outsider" not in names and names == sorted(names)
    assert everyone["results"][0]["subject_type"] == "auth.User"
    assert [item["subject_id"] for item in searched["results"]] == [other_member.id]
    assert [item["subject_id"] for item in excluded["results"]] == [api_user.id]


@pytest.mark.django_db
def test_options_are_paginated(api_client, agent, member, other_member):
    page = api_client.get(permissions_url(agent, options=True), {"size": 2}).json()

    assert page["count"] == 3 and len(page["results"]) == 2 and page["next"]
    too_big = api_client.get(permissions_url(agent, options=True), {"size": 500})
    assert too_big.status_code == 400


@pytest.mark.django_db
def test_removing_a_member_prunes_the_rules(
    agent, member, other_member, api_client, api_user
):
    api_client.put(
        permissions_url(agent, "chat"),
        {"role": "CUSTOM", "subjects": [subject(member), subject(other_member)]},
    )

    workspace_user = WorkspaceUser.objects.get(workspace=agent.workspace, user=member)
    CoreHandler().delete_workspace_user(api_user, workspace_user)

    rule = AgentParticipationRule.objects.get(agent=agent, capability="chat")
    assert list(rule.users.values_list("id", flat=True)) == [other_member.id]


@pytest.mark.django_db
def test_the_permissions_object(api_client, agent, member, api_user):
    manager = permission_manager_type_registry.get("agent_participation")
    api_client.put(permissions_url(agent, "chat"), {"role": "ADMIN"})
    api_client.put(permissions_url(agent, "continue"), {"role": "ADMIN"})
    api_client.put(permissions_url(agent, "approve"), {"role": "ADMIN"})

    for_member = manager.get_permissions_object(member, agent.workspace)
    for_admin = manager.get_permissions_object(api_user, agent.workspace)

    assert for_member == {
        "denied": {
            "agent_application.create_conversation": [agent.id],
            "agent_application.create_message": [agent.id],
            "agent_application.approve_tool_calls": [agent.id],
        },
        "allowed": {"agent_application.continue_triggered_conversation": []},
    }
    assert for_admin == {
        "denied": {},
        "allowed": {"agent_application.continue_triggered_conversation": [agent.id]},
    }
    assert manager.get_permissions_object(member, None) is None


@pytest.mark.django_db
def test_an_update_broadcasts_permissions_updated(
    api_client, agent, member, api_user, mocker, django_capture_on_commit_callbacks
):
    broadcast = mocker.patch("baserow.contrib.agents.receivers.broadcast_to_users")

    with django_capture_on_commit_callbacks(execute=True):
        api_client.put(permissions_url(agent, "chat"), {"role": "ADMIN"})

    broadcast.delay.assert_called_once()
    user_ids, payload, _ = broadcast.delay.call_args.args
    assert set(user_ids) == {member.id, api_user.id}
    assert payload == {
        "type": "permissions_updated",
        "workspace_id": agent.workspace_id,
    }


def exported_config():
    return ImportExportConfig(
        include_permission_data=True, is_duplicate=True, exclude_sensitive_data=False
    )


@pytest.mark.django_db
def test_duplicating_an_agent_keeps_the_rules(
    api_client, api_user, agent, member, other_member
):
    api_client.put(
        permissions_url(agent, "chat"),
        {"role": "CUSTOM", "subjects": [subject(member), subject(other_member)]},
    )
    api_client.put(permissions_url(agent, "continue"), {"role": "ADMIN"})

    copy = CoreHandler().duplicate_application(api_user, agent).specific

    rules = {
        rule.capability: (rule.role, sorted(u.id for u in rule.users.all()))
        for rule in AgentParticipationRule.objects.filter(agent=copy)
    }
    assert rules == {
        "chat": ("CUSTOM", sorted([member.id, other_member.id])),
        "continue": ("ADMIN", []),
    }
    assert AgentApplication.objects.filter(id=agent.id).exists()


@pytest.mark.django_db
def test_import_drops_people_who_left_and_skips_unusable_rules(
    api_client, agent, member, other_member, api_user
):
    from baserow.contrib.agents.serialization import (
        AgentParticipationSerializationProcessorType as Processor,
    )

    config = exported_config()
    serialized = {
        "agent_participation_rules": [
            {"capability": "chat", "role": "CUSTOM", "users": [member.id, 99999]},
            {"capability": "approve", "role": "CUSTOM", "users": [99999]},
            {"capability": "bogus", "role": "EDITOR", "users": []},
            {"capability": "continue", "role": "FOO", "users": []},
            "nonsense",
        ]
    }

    Processor.import_serialized(agent.workspace, agent, serialized, config)

    rules = AgentParticipationRule.objects.filter(agent=agent)
    assert [(r.capability, r.role) for r in rules] == [("chat", "CUSTOM")]
    assert list(rules[0].users.values_list("id", flat=True)) == [member.id]


@pytest.mark.django_db
def test_export_leaves_rules_out_without_permission_data(agent):
    from baserow.contrib.agents.serialization import (
        AgentParticipationSerializationProcessorType as Processor,
    )

    AgentParticipationRule.objects.create(agent=agent, capability="chat", role="ADMIN")
    config = ImportExportConfig(include_permission_data=False)

    assert Processor.export_serialized(agent.workspace, agent, config) is None
    assert Processor.export_serialized(agent.workspace, agent, exported_config()) == {
        "agent_participation_rules": [
            {"capability": "chat", "role": "ADMIN", "users": []}
        ]
    }
    # Another workspace never receives the rules.
    Processor.import_serialized(
        None, agent, {"agent_participation_rules": []}, exported_config()
    )
