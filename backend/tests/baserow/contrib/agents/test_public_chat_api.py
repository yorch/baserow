import json
from uuid import uuid4

from django.test import override_settings
from django.urls import reverse

import pytest
from asgiref.sync import async_to_sync
from rest_framework.test import APIClient

from baserow.contrib.agent.models import AgentConversation
from baserow.contrib.agents.api.views import filter_record
from baserow.contrib.agents.constants import CONVERSATION_CLAIM
from baserow.contrib.agents.models import PublicChatAgentChannel
from baserow.contrib.agents.public_chat import PublicChatHandler
from baserow.core.chat_runs.models import ChatRun
from baserow.core.public_sharing import decode_public_access_token
from tests.baserow.contrib.agent.utils import run_reply

HEADER = "HTTP_BASEROW_AGENT_CHAT_AUTHORIZATION"
KEY = "a" * 32


def url(name: str, slug: str) -> str:
    return reverse(f"api:agent_public_chat:{name}", kwargs={"slug": slug})


@pytest.fixture
def visitor():
    """An anonymous client: no JWT of a user."""

    return APIClient()


def start(visitor, chat, content="Hello", key=KEY, token=None):
    headers = {HEADER: f"JWT {token}"} if token else {}
    return visitor.post(
        url("conversations", chat.slug),
        {"key": key, "content": content},
        format="json",
        **headers,
    )


def bearer(token):
    return {HEADER: f"JWT {token}"}


@pytest.mark.django_db
def test_info_without_password_shows_the_chat(visitor, public_chat):
    public_chat.welcome_text = "Welcome!"
    public_chat.accent_color = "#112233"
    public_chat.save()
    public_chat.agent.suggested_messages = ["What can you do?"]
    public_chat.agent.save()

    response = visitor.get(url("info", public_chat.slug))

    assert response.status_code == 200
    assert response.json() == {
        "title": "Ask us",
        "welcome_text": "Welcome!",
        "suggested_messages": ["What can you do?"],
        "password_protected": False,
        "has_access": True,
        "accent_color": "#112233",
        "background": "gradient",
        "background_color": "",
    }
    assert (
        "no-cache" in response["Cache-Control"]
        or "max-age=0" in (response["Cache-Control"])
    )


@pytest.mark.django_db
def test_info_falls_back_to_the_agent_name(visitor, public_chat):
    public_chat.title = ""
    public_chat.save()

    assert visitor.get(url("info", public_chat.slug)).json()["title"] == (
        public_chat.agent.name
    )


@pytest.mark.django_db
def test_info_of_a_password_chat_reveals_only_the_appearance(visitor, password_chat):
    password_chat.welcome_text = "Secret welcome"
    password_chat.accent_color = "#abcdef"
    password_chat.save()
    password_chat.agent.suggested_messages = ["Hidden"]
    password_chat.agent.save()

    data = visitor.get(url("info", password_chat.slug)).json()

    assert data["title"] == "" and data["welcome_text"] == ""
    assert data["suggested_messages"] == []
    assert data["password_protected"] is True and data["has_access"] is False
    assert data["accent_color"] == "#abcdef"


@pytest.mark.django_db
def test_a_valid_token_opens_the_info(visitor, password_chat):
    token = PublicChatHandler().create_access_token(password_chat)

    data = visitor.get(url("info", password_chat.slug), **bearer(token)).json()

    assert data["has_access"] is True and data["title"] == "Ask us"


@pytest.mark.django_db
def test_a_garbage_token_is_treated_as_missing(visitor, password_chat):
    response = visitor.get(url("info", password_chat.slug), **bearer("nonsense"))

    assert response.json()["has_access"] is False


@pytest.mark.django_db
def test_auth_exchanges_the_password_for_a_token(visitor, password_chat):
    response = visitor.post(
        url("auth", password_chat.slug), {"password": "correct horse"}, format="json"
    )

    assert response.status_code == 200
    claims = decode_public_access_token(
        password_chat.slug, password_chat.password, response.json()["access_token"]
    )
    assert CONVERSATION_CLAIM not in claims


@pytest.mark.django_db
def test_auth_with_a_wrong_password_is_refused(visitor, password_chat):
    response = visitor.post(
        url("auth", password_chat.slug), {"password": "wrong"}, format="json"
    )

    assert response.status_code == 401
    assert response.json()["error"] == "ERROR_AGENT_PUBLIC_CHAT_WRONG_PASSWORD"


@pytest.mark.django_db
def test_auth_of_an_open_chat_accepts_any_password(visitor, public_chat):
    response = visitor.post(
        url("auth", public_chat.slug), {"password": "anything"}, format="json"
    )

    assert response.status_code == 200


@pytest.mark.django_db
def test_start_conversation_returns_messages_run_and_token(visitor, public_chat):
    response = start(visitor, public_chat)

    assert response.status_code == 200, response.json()
    data = response.json()
    assert [message["role"] for message in data["messages"]] == ["visitor", "assistant"]
    assert data["messages"][0]["content"] == "Hello"
    assert set(data["messages"][0]) == {"id", "role", "content", "status", "created_on"}
    assert data["run_id"]
    claims = decode_public_access_token(
        public_chat.slug, public_chat.password, data["token"]
    )
    conversation = AgentConversation.objects.get(channel=public_chat)
    assert claims[CONVERSATION_CLAIM] == str(conversation.uuid)
    assert conversation.shared and conversation.started_by_channel


@pytest.mark.django_db
def test_start_conversation_is_idempotent_and_conflicts_on_other_content(
    visitor, public_chat
):
    first = start(visitor, public_chat).json()
    second = start(visitor, public_chat).json()
    conflict = start(visitor, public_chat, content="Something else")

    assert second["token"] == first["token"]
    assert AgentConversation.objects.filter(channel=public_chat).count() == 1
    assert conflict.status_code == 409
    assert conflict.json()["error"] == "ERROR_AGENT_MESSAGE_CONFLICT"


@pytest.mark.django_db
def test_start_conversation_validates_the_key_and_the_content(visitor, public_chat):
    bad_key = start(visitor, public_chat, key="short")
    blank = start(visitor, public_chat, content="   ")

    assert bad_key.status_code == 400
    assert bad_key.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"
    assert blank.status_code == 400


@pytest.mark.django_db
def test_start_conversation_needs_the_password_token(visitor, password_chat):
    refused = start(visitor, password_chat)
    token = PublicChatHandler().create_access_token(password_chat)
    accepted = start(visitor, password_chat, token=token)

    assert refused.status_code == 401
    assert refused.json()["error"] == "ERROR_AGENT_PUBLIC_CHAT_UNAUTHORIZED"
    assert accepted.status_code == 200


@pytest.mark.django_db
def test_reload_conversation_with_its_token(visitor, public_chat):
    started = start(visitor, public_chat).json()

    response = visitor.get(
        url("conversation", public_chat.slug), **bearer(started["token"])
    )

    assert response.status_code == 200
    assert [m["role"] for m in response.json()["messages"]] == ["visitor", "assistant"]


@pytest.mark.django_db
def test_conversation_needs_a_conversation_token(visitor, password_chat):
    access = PublicChatHandler().create_access_token(password_chat)

    none = visitor.get(url("conversation", password_chat.slug))
    only_access = visitor.get(url("conversation", password_chat.slug), **bearer(access))

    assert none.status_code == 401 and only_access.status_code == 401


@pytest.mark.django_db
def test_a_token_of_another_chat_is_refused(visitor, public_chat, configured_agent):
    other = PublicChatAgentChannel.objects.create(agent=public_chat.agent)
    started = start(visitor, public_chat).json()

    response = visitor.get(url("conversation", other.slug), **bearer(started["token"]))

    assert response.status_code == 401


@pytest.mark.django_db
def test_a_deleted_conversation_is_not_found(visitor, public_chat):
    started = start(visitor, public_chat).json()
    AgentConversation.objects.filter(channel=public_chat).update(trashed=True)

    response = visitor.get(
        url("conversation", public_chat.slug), **bearer(started["token"])
    )

    assert response.status_code == 404
    assert response.json()["error"] == "ERROR_AGENT_CONVERSATION_DOES_NOT_EXIST"


def finish_runs():
    """Let the worker answer every run, so the next message is accepted."""

    for run in ChatRun.objects.filter(status__in=("queued", "running")):
        run_reply(run)


@pytest.mark.django_db
def test_send_message_is_idempotent_and_conflicts_on_other_content(
    visitor, public_chat
):
    started = start(visitor, public_chat).json()
    finish_runs()
    message_uuid = str(uuid4())
    headers = bearer(started["token"])
    body = {"uuid": message_uuid, "content": "Again"}

    first = visitor.post(
        url("messages", public_chat.slug), body, format="json", **headers
    )
    retry = visitor.post(
        url("messages", public_chat.slug), body, format="json", **headers
    )
    conflict = visitor.post(
        url("messages", public_chat.slug),
        {"uuid": message_uuid, "content": "Different"},
        format="json",
        **headers,
    )

    assert first.status_code == 200, first.json()
    assert retry.status_code == 200
    assert retry.json()["messages"][0]["id"] == first.json()["messages"][0]["id"]
    assert conflict.status_code == 409
    assert conflict.json()["error"] == "ERROR_AGENT_MESSAGE_CONFLICT"


@pytest.mark.django_db
def test_send_message_without_a_token_is_unauthorized(visitor, public_chat):
    response = visitor.post(
        url("messages", public_chat.slug),
        {"uuid": str(uuid4()), "content": "Hi"},
        format="json",
    )

    assert response.status_code == 401


@pytest.mark.django_db
def test_stop_without_a_running_reply_returns_null(visitor, public_chat):
    started = start(visitor, public_chat).json()

    response = visitor.post(
        url("stop", public_chat.slug), format="json", **bearer(started["token"])
    )

    assert response.status_code == 200
    assert "status" in response.json()


@pytest.mark.django_db
def test_stop_requires_a_conversation_token(visitor, public_chat):
    assert visitor.post(url("stop", public_chat.slug)).status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize(
    "change",
    [
        lambda chat: chat.__class__.objects.filter(id=chat.id).update(enabled=False),
        lambda chat: chat.agent.__class__.objects.filter(id=chat.agent.id).update(
            trashed=True
        ),
        lambda chat: chat.agent.workspace.__class__.objects.filter(
            id=chat.agent.workspace_id
        ).update(trashed=True),
    ],
    ids=["disabled", "agent trashed", "workspace trashed"],
)
def test_unavailable_chats_answer_not_found_everywhere(visitor, public_chat, change):
    started = start(visitor, public_chat).json()
    change(public_chat)
    headers = bearer(started["token"])
    slug = public_chat.slug

    responses = [
        visitor.get(url("info", slug)),
        visitor.post(url("auth", slug), {"password": "x"}, format="json"),
        start(visitor, public_chat, key="b" * 32),
        visitor.get(url("conversation", slug), **headers),
        visitor.post(
            url("messages", slug),
            {"uuid": str(uuid4()), "content": "Hi"},
            format="json",
            **headers,
        ),
        visitor.post(url("stop", slug), **headers),
    ]

    assert [r.status_code for r in responses] == [404] * len(responses)
    assert {r.json()["error"] for r in responses} == {
        "ERROR_AGENT_CHANNEL_DOES_NOT_EXIST"
    }


@pytest.mark.django_db
def test_a_trashed_channel_is_not_found(visitor, public_chat):
    public_chat.trashed = True
    public_chat.save()

    assert visitor.get(url("info", public_chat.slug)).status_code == 404


@pytest.mark.django_db
def test_unknown_slug_is_not_found(visitor):
    assert visitor.get(url("info", "does-not-exist")).status_code == 404


@pytest.mark.django_db
def test_the_widget_iframe_can_chat_through_the_widget_slug(visitor, widget):
    # The widget's iframe is the public chat page opened with the widget's slug.
    assert visitor.get(url("info", widget.slug)).status_code == 200
    started = start(visitor, widget)
    assert started.status_code == 200
    reload = visitor.get(
        url("conversation", widget.slug), **bearer(started.json()["token"])
    )
    assert reload.status_code == 200

    widget.enabled = False
    widget.save()
    assert visitor.get(url("info", widget.slug)).status_code == 404


@pytest.mark.django_db
def test_changing_the_password_closes_every_token(visitor, password_chat):
    access = PublicChatHandler().create_access_token(password_chat)
    started = start(visitor, password_chat, token=access).json()
    password_chat.password = PublicChatAgentChannel.hash_password("another password")
    password_chat.save()

    reload = visitor.get(
        url("conversation", password_chat.slug), **bearer(started["token"])
    )
    info = visitor.get(url("info", password_chat.slug), **bearer(access)).json()

    assert reload.status_code == 401
    assert info["has_access"] is False


@pytest.mark.django_db
def test_removing_the_password_invalidates_conversation_tokens(visitor, password_chat):
    access = PublicChatHandler().create_access_token(password_chat)
    started = start(visitor, password_chat, token=access).json()
    password_chat.password = ""
    password_chat.save()

    reload = visitor.get(
        url("conversation", password_chat.slug), **bearer(started["token"])
    )

    assert reload.status_code == 401


@pytest.mark.django_db
def test_active_run_limits_answer_busy(visitor, public_chat):
    with override_settings(BASEROW_AGENT_MAX_ACTIVE_RUNS_PER_WORKSPACE=1):
        from baserow.core.chat_runs.exceptions import ChatRunLimitReached

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(
                "baserow.contrib.agent.handler.AgentHandler.start_channel_conversation",
                lambda *args, **kwargs: (_ for _ in ()).throw(ChatRunLimitReached()),
            )
            response = start(visitor, public_chat)

    assert response.status_code == 429
    assert response.json()["error"] == "ERROR_AGENT_BUSY"


@pytest.mark.django_db
def test_widget_script_is_served_for_a_widget(visitor, widget):
    widget.accent_color = "#ffffff"
    widget.title = 'Say "hi" </script>'
    widget.save()

    response = visitor.get(url("widget", widget.slug))

    assert response.status_code == 200
    assert response["Content-Type"] == "text/javascript; charset=utf-8"
    assert response["Cache-Control"] == "public, max-age=300"
    body = response.content.decode()
    assert f"baserow-agent-widget-{widget.slug}" in body
    assert "</script>" not in body
    assert "<\\/script>" in body
    # White text would be unreadable on a white button.
    assert '"textColor": "#000000"' in body
    assert "__WIDGET_CONFIG__" not in body


@pytest.mark.django_db
def test_widget_script_defaults(visitor, widget):
    body = visitor.get(url("widget", widget.slug)).content.decode()

    assert '"color": "#202128"' in body
    assert '"textColor": "#ffffff"' in body
    assert '"text": "Chat with us"' in body
    assert '"position": "bottom_right"' in body
    assert f'"title": "{widget.agent.name}"' in body
    assert "public/agent-chat/" in body and "embedded=true" in body


@pytest.mark.django_db
def test_widget_script_is_not_served_for_a_plain_chat(visitor, public_chat, widget):
    assert visitor.get(url("widget", public_chat.slug)).status_code == 404
    widget.enabled = False
    widget.save()
    assert visitor.get(url("widget", widget.slug)).status_code == 404


def stream_url(slug: str, **query) -> str:
    base = reverse("api:agent_public_chat_stream:stream", kwargs={"slug": slug})
    return base + "?" + "&".join(f"{key}={value}" for key, value in query.items())


def read_stream(response) -> list[dict]:
    async def read():
        return b"".join([part async for part in response.streaming_content])

    body = async_to_sync(read)().decode()
    return [json.loads(part) for part in body.split("\n\n") if part.strip()]


@pytest.mark.django_db
def test_stream_of_a_finished_reply_ends_with_the_visitor_message(visitor, public_chat):
    started = start(visitor, public_chat).json()
    finish_runs()

    response = visitor.get(
        stream_url(public_chat.slug, run_id=started["run_id"]),
        **bearer(started["token"]),
    )

    assert response.status_code == 200
    assert response["Content-Type"] == "text/event-stream"
    assert response["X-Accel-Buffering"] == "no"
    records = read_stream(response)
    finished = records[-1]
    assert finished["kind"] == "run.finished"
    assert finished["data"]["status"] == "completed"
    assert set(finished["data"]["message"]) == {
        "id",
        "role",
        "content",
        "status",
        "created_on",
    }
    assert finished["data"]["message"]["content"] == "Hello from the agent"


@pytest.mark.django_db
def test_stream_needs_the_conversation_token_and_a_valid_query(visitor, public_chat):
    started = start(visitor, public_chat).json()
    headers = bearer(started["token"])

    no_token = visitor.get(stream_url(public_chat.slug, run_id=started["run_id"]))
    no_run = visitor.get(stream_url(public_chat.slug), **headers)
    bad_cursor = visitor.get(
        stream_url(public_chat.slug, run_id=started["run_id"], cursor="nope"),
        **headers,
    )

    assert no_token.status_code == 401
    assert no_run.status_code == 400
    assert no_run.json()["error"] == "ERROR_QUERY_PARAMETER_VALIDATION"
    assert bad_cursor.status_code == 400


@pytest.mark.django_db
def test_stream_refuses_a_run_of_another_conversation(visitor, public_chat):
    mine = start(visitor, public_chat).json()
    other = start(visitor, public_chat, key="c" * 32).json()

    response = visitor.get(
        stream_url(public_chat.slug, run_id=other["run_id"]), **bearer(mine["token"])
    )

    assert response.status_code == 404
    assert response.json()["error"] == "ERROR_CHAT_RUN_DOES_NOT_EXIST"


@pytest.mark.django_db
def test_stream_refuses_head_requests(visitor, public_chat):
    started = start(visitor, public_chat).json()

    response = visitor.head(
        stream_url(public_chat.slug, run_id=started["run_id"]),
        **bearer(started["token"]),
    )

    assert response.status_code == 405


def test_stream_records_are_filtered_for_visitors():
    cursor = "1-0"

    def record(kind, data, replayed=False):
        return {"kind": kind, "data": data, "cursor": cursor, "replayed": replayed}

    answer = {"segment": 2, "text": "Hi", "variant": None}
    assert filter_record(record("text.delta", answer)) == {
        "kind": "text.delta",
        "data": {"segment": 2, "text": "Hi"},
        "cursor": cursor,
        "replayed": False,
    }
    reasoning = {"segment": 1, "text": "thinking", "variant": "reasoning"}
    assert filter_record(record("text.delta", reasoning))["kind"] == "run.heartbeat"
    baseline = {"segment": 3, "text": "so far", "variant": None, "steps": [{"id": 1}]}
    assert filter_record(record("run.baseline", baseline))["data"] == {
        "segment": 3,
        "text": "so far",
    }
    for kind in ("step", "progress", "run.started", "run.heartbeat"):
        filtered = filter_record(record(kind, {"secret": "tool input"}))
        assert filtered == {
            "kind": "run.heartbeat",
            "data": {},
            "cursor": cursor,
            "replayed": False,
        }
    assert filter_record(
        record("run.replay_unavailable", {"reason": "expired", "x": 1})
    )["data"] == {"reason": "expired"}
    finished = filter_record(
        record(
            "run.finished",
            {
                "status": "completed",
                "error_code": "",
                "message": {
                    "uuid": "u",
                    "role": "assistant",
                    "content": "Done",
                    "status": "completed",
                    "created_on": "2026-01-01T00:00:00Z",
                    "steps": [{"tool": "delete_rows"}],
                },
            },
        )
    )
    assert finished["data"] == {
        "status": "completed",
        "message": {
            "id": "u",
            "role": "assistant",
            "content": "Done",
            "status": "completed",
            "created_on": "2026-01-01T00:00:00Z",
        },
    }
    no_message = filter_record(
        record("run.finished", {"status": "failed", "message": None})
    )
    assert no_message["data"] == {"status": "failed", "message": None}


@pytest.mark.django_db
@override_settings(BASEROW_AGENT_PUBLIC_CHAT_AUTH_THROTTLE_RATE="2/m")
def test_password_guesses_are_throttled_per_chat(
    visitor, password_chat, configured_agent, api_user
):
    for _ in range(2):
        response = visitor.post(
            url("auth", password_chat.slug), {"password": "wrong"}, format="json"
        )
        assert response.status_code == 401

    response = visitor.post(
        url("auth", password_chat.slug), {"password": "correct horse"}, format="json"
    )
    assert response.status_code == 429

    # Another chat has its own budget.
    other = PublicChatAgentChannel.objects.create(
        agent=configured_agent(user=api_user), title="Other"
    )
    response = visitor.post(url("auth", other.slug), {"password": "x"}, format="json")
    assert response.status_code == 200


@pytest.mark.django_db
@override_settings(BASEROW_AGENT_PUBLIC_CHAT_AUTH_THROTTLE_RATE="")
def test_the_password_throttle_can_be_disabled(visitor, password_chat):
    for _ in range(5):
        response = visitor.post(
            url("auth", password_chat.slug), {"password": "wrong"}, format="json"
        )
        assert response.status_code == 401


@pytest.mark.django_db
@override_settings(BASEROW_AGENT_PUBLIC_CHAT_START_THROTTLE_RATE="2/m")
def test_starting_conversations_is_throttled(visitor, public_chat):
    assert start(visitor, public_chat, key="a" * 32).status_code == 200
    assert start(visitor, public_chat, key="b" * 32).status_code == 200

    assert start(visitor, public_chat, key="c" * 32).status_code == 429
