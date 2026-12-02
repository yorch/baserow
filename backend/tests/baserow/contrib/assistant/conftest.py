from uuid import uuid4

import pytest
from asgiref.sync import sync_to_async
from fakeredis.aioredis import FakeRedis
from pydantic_ai.models.test import TestModel

from baserow.core.chat_runs.buffer import set_buffer_redis
from baserow.core.chat_runs.handler import ChatRunHandler
from baserow.core.chat_runs.journal import ChatRunJournal
from baserow.core.chat_runs.models import ChatRun
from baserow.core.chat_runs.tasks import execute_chat_run


@pytest.fixture(autouse=True)
def legacy_model(settings):
    """A model of the environment, so every workspace can use the assistant."""

    settings.BASEROW_ASSISTANT_LLM_MODEL = "openai:test-model"
    settings.BASEROW_ASSISTANT_LLM_TEMPERATURE = None


@pytest.fixture(autouse=True)
def model_behaviour(mocker):
    """No test reaches a provider: the run uses this model, changeable per test."""

    holder = {"model": TestModel(call_tools=[], custom_output_text="Hello from Kuma")}
    mocker.patch(
        "baserow.contrib.assistant.chat_run_type.create_model",
        side_effect=lambda *args, **kwargs: (holder["model"], {}),
    )
    return holder


@pytest.fixture(autouse=True)
def lease_renewed_in_the_test_transaction(monkeypatch):
    monkeypatch.setattr(
        ChatRunJournal,
        "_renew_lease",
        lambda journal: ChatRunHandler().renew_lease(journal.run.id),
    )
    monkeypatch.setattr(
        "baserow.core.chat_runs.journal.sync_to_async",
        lambda function, thread_sensitive=True: sync_to_async(function),
    )


@pytest.fixture(autouse=True)
def buffer_redis():
    client = FakeRedis(decode_responses=True)
    set_buffer_redis(client)
    yield client
    set_buffer_redis(None)


@pytest.fixture
def api_user(data_fixture, api_client):
    user, token = data_fixture.create_user_and_token()
    api_client.credentials(HTTP_AUTHORIZATION=f"JWT {token}")
    api_client.default_format = "json"
    return user


@pytest.fixture
def workspace(data_fixture, api_user):
    return data_fixture.create_workspace(user=api_user)


@pytest.fixture
def send(api_client, workspace):
    """Send a message in a chat and return the response."""

    def do(content="Hello", chat_uuid=None, workspace_=None, headers=None, **extra):
        target = workspace_ or workspace
        chat_uuid = chat_uuid or uuid4()
        return api_client.post(
            f"/api/assistant/chat/{chat_uuid}/messages/",
            {
                "content": content,
                "ui_context": {"workspace": {"id": target.id, "name": target.name}},
                **extra,
            },
            **(headers or {}),
        )

    return do


def run_answer(run_id) -> ChatRun:
    """Answer the run like a worker."""

    execute_chat_run.apply(args=[str(run_id)])
    return ChatRun.objects.get(id=run_id)
