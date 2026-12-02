from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

import pytest
from pydantic_ai.messages import ModelRequest, ModelResponse

from baserow.contrib.assistant.constants import HISTORY_WINDOW
from baserow.contrib.assistant.history import (
    append_turn,
    dump_history,
    load_history,
)
from baserow.contrib.assistant.models import (
    AssistantChat,
    AssistantChatMessage,
    AssistantChatPrediction,
)
from baserow.contrib.assistant.operations import ChatAssistantChatOperationType
from baserow.contrib.assistant.tasks import delete_old_unrated_predictions
from baserow.core.ai_provider.constants import AI_PROVIDER_FEATURE_KUMA
from baserow.core.ai_provider.models import (
    AIProviderConfig,
    AIProviderFeatureSetting,
    AIProviderModel,
)
from baserow.core.ai_provider.registries import ai_provider_model_feature_type_registry
from baserow.core.ai_provider.resolution import clear_ai_provider_state_cache
from baserow.core.handler import CoreHandler


@pytest.fixture
def kuma():
    return ai_provider_model_feature_type_registry.get(AI_PROVIDER_FEATURE_KUMA)


def create_model(workspace=None, tools="success", feature_types=("kuma",), **kwargs):
    provider = AIProviderConfig.objects.create(
        workspace=workspace, provider_type="openai", api_key="key"
    )
    return AIProviderModel.objects.create(
        provider_config=provider,
        model_identifier="gpt-test",
        feature_types=list(feature_types),
        last_test_capabilities={"tools": {"status": tools}},
        **kwargs,
    )


@pytest.mark.django_db
def test_the_feature_needs_text_and_tools(kuma):
    assert kuma.supports_default_model
    assert kuma.required_model_capabilities == ("text", "tools")


@pytest.mark.django_db
def test_the_environment_model_serves_when_nothing_is_selected(
    kuma, workspace, settings
):
    model, source = kuma.resolve_model(workspace)

    assert source == "legacy"
    assert (model.provider_type, model.model_identifier) == ("openai", "test-model")
    assert kuma.get_workspace_availability(workspace) == {
        "is_enabled": True,
        "state": "legacy",
    }

    settings.BASEROW_ASSISTANT_LLM_MODEL = ""
    assert kuma.resolve_model(workspace) == (None, "unavailable")
    assert kuma.get_workspace_availability(None)["is_enabled"] is False
    settings.BASEROW_ASSISTANT_LLM_MODEL = "not-a-pair"
    assert kuma.resolve_model(workspace) == (None, "unavailable")


@pytest.mark.django_db
def test_a_selected_model_wins_over_the_environment(kuma, workspace):
    model = create_model(workspace)
    AIProviderFeatureSetting.objects.create(
        workspace=workspace, feature_type="kuma", model=model
    )

    resolved, source = kuma.resolve_model(workspace)

    assert source == "database"
    assert (resolved.provider_type, resolved.model_identifier, resolved.source) == (
        "openai",
        "gpt-test",
        "database",
    )
    assert resolved.tools_supported is True
    assert kuma.get_workspace_availability(workspace)["is_enabled"] is True


@pytest.mark.django_db
def test_an_instance_model_is_inherited_and_an_excluded_one_never_falls_back(
    kuma, workspace
):
    model = create_model(None)
    AIProviderFeatureSetting.objects.create(
        workspace=None, feature_type="kuma", model=model
    )
    assert kuma.resolve_model(workspace)[1] == "database"

    model.provider_config.excluded_workspaces.add(workspace)
    clear_ai_provider_state_cache()

    assert kuma.resolve_model(workspace) == (None, "unavailable")


@pytest.mark.django_db
def test_a_disabled_assistant_has_no_model(kuma, workspace):
    AIProviderFeatureSetting.objects.create(
        workspace=workspace, feature_type="kuma", model=None, is_enabled=False
    )

    assert kuma.resolve_model(workspace) == (None, "disabled")
    assert kuma.get_workspace_availability(workspace)["is_enabled"] is False


@pytest.mark.django_db
def test_a_model_that_failed_the_tool_test_is_not_supported(workspace, send):
    model = create_model(workspace, tools="failure")
    AIProviderFeatureSetting.objects.create(
        workspace=workspace, feature_type="kuma", model=model
    )

    response = send()

    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_ASSISTANT_MODEL_NOT_SUPPORTED"


@pytest.mark.django_db
def test_the_settings_say_whether_the_assistant_is_available(api_client, settings):
    url = "/api/settings/"
    assert api_client.get(url).json()["kuma"] == {"is_enabled": True}

    settings.BASEROW_ASSISTANT_LLM_MODEL = ""

    assert api_client.get(url).json()["kuma"] == {"is_enabled": False}


@pytest.mark.django_db
def test_the_workspace_reports_whether_the_assistant_is_available(
    api_client, api_user, workspace
):
    response = api_client.get("/api/workspaces/")

    assert response.json()[0]["ai_features"]["kuma"]["is_enabled"] is True


@pytest.mark.django_db
def test_every_member_may_chat_and_strangers_may_not(data_fixture, workspace, api_user):
    handler = CoreHandler()
    viewer = data_fixture.create_user(workspace=workspace)
    stranger = data_fixture.create_user()

    for user in (api_user, viewer):
        handler.check_permissions(
            user,
            ChatAssistantChatOperationType.type,
            workspace=workspace,
            context=workspace,
        )
    with pytest.raises(Exception):
        handler.check_permissions(
            stranger,
            ChatAssistantChatOperationType.type,
            workspace=workspace,
            context=workspace,
        )


def test_the_history_keeps_a_window_that_starts_with_a_request():
    messages = []
    for index in range(HISTORY_WINDOW):
        messages = append_turn(messages, f"question {index}", f"answer {index}")

    assert len(messages) <= HISTORY_WINDOW
    assert isinstance(messages[0], ModelRequest)
    assert isinstance(messages[-1], ModelResponse)
    assert messages[-1].parts[0].content == f"answer {HISTORY_WINDOW - 1}"
    assert load_history(dump_history(messages)) == messages
    assert load_history(None) == []
    assert load_history(b"not json") == []


@pytest.mark.django_db
def test_old_unrated_predictions_are_deleted_and_rated_ones_kept(data_fixture):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    chat = AssistantChat.objects.create(user=user, workspace=workspace, title="Chat")

    def prediction(age_days, sentiment=None):
        human = AssistantChatMessage.objects.create(
            chat=chat, role="human", content=str(uuid4())
        )
        answer = AssistantChatMessage.objects.create(
            chat=chat, role="ai", content="Answer"
        )
        AssistantChatMessage.objects.filter(id=answer.id).update(
            created_on=timezone.now() - timedelta(days=age_days)
        )
        return AssistantChatPrediction.objects.create(
            human_message=human, ai_response=answer, human_sentiment=sentiment
        )

    old = prediction(31)
    old_rated = prediction(31, sentiment=1)
    recent = prediction(2)

    delete_old_unrated_predictions()

    assert set(AssistantChatPrediction.objects.values_list("id", flat=True)) == {
        old_rated.id,
        recent.id,
    }
    assert not AssistantChatPrediction.objects.filter(id=old.id).exists()
    assert AssistantChatMessage.objects.filter(role="ai").count() == 3
