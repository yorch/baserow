import json
from uuid import uuid4

from django.db import transaction
from django.test import override_settings
from django.utils import timezone

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from baserow.contrib.assistant.chat_run_type import AssistantChatRunType
from baserow.contrib.assistant.constants import NOT_STARTED_ANSWER, UNFINISHED_ANSWER
from baserow.contrib.assistant.history import load_history
from baserow.contrib.assistant.models import (
    AssistantChat,
    AssistantChatMessage,
    AssistantChatPrediction,
)
from baserow.core.action.handler import ActionHandler
from baserow.core.action.scopes import WorkspaceActionScopeType
from baserow.core.cache import local_cache
from baserow.core.chat_runs.handler import ChatRunHandler
from baserow.core.chat_runs.models import ChatRun
from baserow.core.models import Application

from .conftest import run_answer


def make_model(respond):
    """A model that answers with ``respond``, also when its answer is streamed."""

    async def stream(messages, info):
        response = respond(messages, info)
        for index, part in enumerate(response.parts):
            if isinstance(part, TextPart):
                yield part.content
            else:
                yield {
                    index: DeltaToolCall(
                        name=part.tool_name,
                        json_args=json.dumps(part.args),
                        tool_call_id=part.tool_call_id,
                    )
                }

    return FunctionModel(respond, stream_function=stream)


def calls_then_answers(calls, answer="All done"):
    """A model that makes the calls one after the other, then answers."""

    sent = []

    def respond(messages, info):
        if len(sent) < len(calls):
            name, arguments = calls[len(sent)]
            sent.append(name)
            return ModelResponse(parts=[ToolCallPart(name, arguments)])
        return ModelResponse(parts=[TextPart(answer)])

    return make_model(respond)


def ai_message():
    return AssistantChatMessage.objects.get(role="ai")


@pytest.mark.django_db
def test_a_run_saves_the_answer_the_history_and_a_prediction(send):
    chat_uuid = uuid4()
    run_id = send("Say hello", chat_uuid).json()["run"]["id"]

    run = run_answer(run_id)

    assert (run.status, run.error_code) == ("completed", "")
    answer = ai_message()
    assert answer.content == "Hello from Kuma"
    assert answer.action_group_id is not None
    assert str(answer.action_group_id) == run.context["action_group_id"]
    assert run.outcome["id"] == answer.id
    assert AssistantChatPrediction.objects.get().prediction == {
        "answer": "Hello from Kuma"
    }
    chat = AssistantChat.objects.get(uuid=chat_uuid)
    history = load_history(chat.message_history)
    assert [type(message).__name__ for message in history] == [
        "ModelRequest",
        "ModelResponse",
    ]


@pytest.mark.django_db
def test_the_title_is_generated_while_it_is_the_provisional_one(send, model_behaviour):
    chat_uuid = uuid4()
    model_behaviour["model"] = make_model(
        lambda messages, info: ModelResponse(
            parts=[TextPart('Title: "**Customer CRM**"')]
        )
    )

    run_answer(send("Build me a customer CRM please", chat_uuid).json()["run"]["id"])

    assert AssistantChat.objects.get(uuid=chat_uuid).title == "Customer CRM"
    run_id = send("And add a table", chat_uuid).json()["run"]["id"]
    assert ChatRun.objects.get(id=run_id).context["generate_title"] is False


@pytest.mark.django_db(transaction=True)
@override_settings(BASEROW_ASSISTANT_ALLOW_WRITE_TOOLS=True)
def test_a_tool_acts_as_the_user_and_the_run_can_be_undone_as_one(
    send, model_behaviour, api_user, workspace
):
    model_behaviour["model"] = calls_then_answers(
        [("create_database", {"name": "CRM"}), ("create_database", {"name": "ERP"})],
        "Created both.",
    )
    run_id = send(
        "Create two databases", headers={"HTTP_CLIENTSESSIONID": "session-1"}
    ).json()["run"]["id"]
    run = ChatRun.objects.get(id=run_id)

    run_answer(run_id)

    assert sorted(Application.objects.values_list("name", flat=True)) == [
        "CRM",
        "ERP",
    ]
    answer = ai_message()
    assert answer.content == "Created both."
    steps = answer.artifacts["steps"]
    assert [(step["tool"], step["status"], step["changes_data"]) for step in steps] == [
        ("create_database", "done", True),
        ("create_database", "done", True),
    ]
    with transaction.atomic():
        done = ActionHandler.undo(
            api_user,
            [WorkspaceActionScopeType.value(workspace.id)],
            run.context["client_session_id"],
        )
    assert len(done) == 2
    assert not Application.objects.exists()


@pytest.mark.django_db(transaction=True)
@override_settings(BASEROW_ASSISTANT_ALLOW_WRITE_TOOLS=True)
def test_a_failing_tool_tells_the_model_and_the_run_goes_on(
    send, model_behaviour, workspace
):
    seen = []

    def respond(messages, info):
        if len(seen) == 0:
            seen.append("called")
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        "update_database", {"database_id": 999999, "name": "New"}
                    )
                ]
            )
        seen.append(str(messages[-1].parts[0].content))
        return ModelResponse(parts=[TextPart("I couldn't find that table.")])

    model_behaviour["model"] = make_model(respond)

    run = run_answer(send("Rename database 999999").json()["run"]["id"])

    assert run.status == "completed"
    assert "not_found" in seen[1]
    step = ai_message().artifacts["steps"][0]
    assert (step["tool"], step["status"]) == ("update_database", "failed")
    assert step["error_code"] == "not_found"


@pytest.mark.django_db
@override_settings(BASEROW_ASSISTANT_ALLOW_WRITE_TOOLS=True)
def test_the_assistant_offers_the_shared_tools_and_its_own(api_user, workspace):
    from baserow.contrib.assistant.tools import AssistantToolBox, get_tool_names
    from baserow.core.mcp.constants import SCOPE_WORKSPACE
    from baserow.core.mcp.registries import FunctionMCPTool, mcp_tool_registry

    shared = {
        tool.type
        for tool in mcp_tool_registry.get_enabled_tools(SCOPE_WORKSPACE)
        if isinstance(tool, FunctionMCPTool) and not tool.off_by_default
    }
    assert set(get_tool_names()) == shared
    assert {"create_database", "list_tables", "create_rows"} <= shared
    box = AssistantToolBox(api_user, workspace, None, None, str(uuid4()))
    assert {tool.name for tool in box.get_tools()} == shared | {"navigate", "ask_user"}
    assert box.describe_call("create_database", {"name": "X"})["changes_data"] is True
    assert box.describe_call("list_tables", {})["changes_data"] is False
    assert box.describe_call("unknown", {}) is None


@pytest.mark.django_db
def test_navigation_is_sent_with_the_tab_that_may_follow_it(
    api_user, workspace, mocker
):
    import asyncio

    from baserow.contrib.assistant.tools import AssistantToolBox

    journal = mocker.Mock()
    box = AssistantToolBox(api_user, workspace, journal, None, str(uuid4()), "tab-1")
    navigate = next(tool for tool in box.get_tools() if tool.name == "navigate")

    asyncio.run(navigate.function(type="database-table", database_id=1, table_id=2))

    journal.emit.assert_called_once_with(
        "navigation",
        {
            "location": {"type": "database-table", "database_id": 1, "table_id": 2},
            "origin_tab_id": "tab-1",
        },
    )


@pytest.mark.django_db
def test_a_user_who_lost_access_while_queued_gets_nothing_run(
    send, data_fixture, api_user, workspace
):
    run_id = send("Hello").json()["run"]["id"]
    workspace.workspaceuser_set.filter(user=api_user).delete()

    run = run_answer(run_id)

    assert (run.status, run.error_code) == ("failed", "access_lost")
    assert ai_message().artifacts["run"] == {
        "status": "failed",
        "error_code": "access_lost",
    }
    history = load_history(AssistantChat.objects.get().message_history)
    assert history[-1].parts[0].content == NOT_STARTED_ANSWER


@pytest.mark.django_db
def test_a_model_that_disappears_while_queued_fails_the_run(send, settings):
    run_id = send("Hello").json()["run"]["id"]
    settings.BASEROW_ASSISTANT_LLM_MODEL = ""

    run = run_answer(run_id)

    assert (run.status, run.error_code) == ("failed", "model_unavailable")


@pytest.mark.django_db
def test_a_model_that_breaks_fails_the_run_and_closes_the_turn(send, model_behaviour):
    def broken(messages, info):
        raise RuntimeError("boom")

    model_behaviour["model"] = make_model(broken)

    run = run_answer(send("Hello").json()["run"]["id"])

    assert (run.status, run.error_code) == ("failed", "failed")
    answer = ai_message()
    assert answer.artifacts["run"]["status"] == "failed"
    assert not AssistantChatPrediction.objects.exists()
    history = load_history(AssistantChat.objects.get().message_history)
    assert UNFINISHED_ANSWER in history[-1].parts[0].content


@pytest.mark.django_db
def test_the_run_type_permissions(send, data_fixture, api_user, workspace):
    run = ChatRun.objects.get(id=send("Hello").json()["run"]["id"])
    chat = AssistantChat.objects.get()
    kind = AssistantChatRunType()
    other = data_fixture.create_user()
    member = data_fixture.create_user(workspace=workspace)

    assert kind.can_read(api_user, run) and kind.can_cancel(api_user, run)
    assert kind.can_follow_chat(api_user, chat.id)
    for user in (other, member):
        assert not kind.can_read(user, run)
        assert not kind.can_cancel(user, run)
        assert not kind.can_follow_chat(user, chat.id)
    workspace.workspaceuser_set.filter(user=api_user).delete()
    local_cache.clear()
    assert not kind.can_read(api_user, run)
    assert not kind.can_follow_chat(api_user, chat.id)


@pytest.mark.django_db
def test_a_lost_run_keeps_the_text_the_user_saw(send):
    run = ChatRun.objects.get(id=send("Hello").json()["run"]["id"])
    run.status, run.error_code = "failed", "interrupted"
    events = [
        {"kind": "text.delta", "data": {"segment": 0, "text": "Partial "}},
        {"kind": "text.delta", "data": {"segment": 0, "text": "answer"}},
    ]

    message = AssistantChatRunType().on_run_lost(run, events)

    assert message["content"] == "Partial answer"
    assert message["run_status"] == "failed"
    assert message["can_submit_feedback"] is False
    history = load_history(AssistantChat.objects.get().message_history)
    assert UNFINISHED_ANSWER in history[-1].parts[0].content


@pytest.mark.django_db
def test_a_run_that_never_started_says_nothing_changed(send):
    run = ChatRun.objects.get(id=send("Hello").json()["run"]["id"])
    run.status, run.error_code = "failed", "not_started"

    message = AssistantChatRunType().on_run_not_started(run)

    assert message["content"] == ""
    history = load_history(AssistantChat.objects.get().message_history)
    assert history[-1].parts[0].content == NOT_STARTED_ANSWER


@pytest.mark.django_db
def test_the_interruption_warning_is_recorded_once(send, api_client):
    chat_uuid = uuid4()
    run = ChatRun.objects.get(id=send("Hello", chat_uuid).json()["run"]["id"])
    kind = AssistantChatRunType()

    kind.ensure_interruption_warning(run)
    kind.ensure_interruption_warning(run)

    human = AssistantChatMessage.objects.get(role="human")
    assert human.artifacts["run_warning"]["run_id"] == str(run.id)
    history = load_history(AssistantChat.objects.get().message_history)
    assert len(history) == 2
    snapshot = api_client.get(f"/api/assistant/chat/{chat_uuid}/messages/").json()
    assert snapshot["messages"][0]["run_warning"]["run_id"] == str(run.id)


@pytest.mark.django_db
def test_earlier_interrupted_turns_are_closed_before_a_new_run(send):
    chat_uuid = uuid4()
    run = ChatRun.objects.get(id=send("First", chat_uuid).json()["run"]["id"])
    run.status, run.error_code = "failed", "interrupted"
    run.started_on = timezone.now()
    run.finished_on = timezone.now()
    run.save()

    assert send("Second", chat_uuid).status_code == 201

    history = load_history(AssistantChat.objects.get().message_history)
    assert [message.parts[0].content for message in history][:2] == [
        "First",
        UNFINISHED_ANSWER,
    ]


@pytest.mark.django_db
def test_the_outcome_reads_the_current_rating_and_survives_a_deleted_chat(
    send, api_client
):
    run = run_answer(send("Hello").json()["run"]["id"])
    answer = ai_message()
    api_client.put(
        f"/api/assistant/messages/{answer.id}/feedback/", {"sentiment": "LIKE"}
    )
    kind = AssistantChatRunType()

    assert kind.serialize_outcome(run)["human_sentiment"] == "LIKE"

    AssistantChat.objects.all().delete()
    run = ChatRunHandler().get_run(run.id)
    assert kind.serialize_outcome(run) == run.outcome


@pytest.mark.django_db
def test_write_tools_are_not_offered_by_default(api_user, workspace):
    from baserow.contrib.assistant.tools import AssistantToolBox, get_tool_names
    from baserow.core.mcp.constants import SCOPE_WORKSPACE
    from baserow.core.mcp.registries import FunctionMCPTool, mcp_tool_registry

    names = set(get_tool_names())
    by_name = {
        tool.type: tool
        for tool in mcp_tool_registry.get_enabled_tools(SCOPE_WORKSPACE)
        if isinstance(tool, FunctionMCPTool)
    }
    assert {"list_tables", "list_table_rows"} <= names
    assert "create_database" not in names
    assert all(by_name[name].read_only for name in names)

    box = AssistantToolBox(api_user, workspace, None, None, str(uuid4()))
    assert {tool.name for tool in box.get_tools()} == names | {"navigate", "ask_user"}
    assert box.describe_call("create_database", {"name": "X"}) is None


@pytest.mark.django_db
@override_settings(BASEROW_ASSISTANT_ALLOW_WRITE_TOOLS=True)
def test_write_tools_are_offered_when_allowed():
    from baserow.contrib.assistant.tools import get_tool_names

    assert {"create_database", "update_database", "list_tables"} <= set(
        get_tool_names()
    )
