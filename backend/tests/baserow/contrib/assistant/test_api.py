from uuid import uuid4

import pytest

from baserow.contrib.assistant.models import (
    AssistantChat,
    AssistantChatMessage,
    AssistantChatPrediction,
)
from baserow.core.chat_runs.models import ChatRun

from .conftest import run_answer


@pytest.mark.django_db
def test_send_creates_the_chat_the_message_and_a_run(send, api_user, workspace):
    chat_uuid = uuid4()

    response = send("  Build a\nCRM  ", chat_uuid)

    assert response.status_code == 201, response.json()
    body = response.json()
    chat = AssistantChat.objects.get(uuid=chat_uuid)
    assert (chat.user, chat.workspace) == (api_user, workspace)
    assert chat.title == "Build a CRM"
    run = ChatRun.objects.get()
    assert body["run"]["id"] == str(run.id)
    assert body["run"]["chat_id"] == chat.id
    assert body["run"]["human_message_id"] == body["human_message"]["id"]
    assert body["human_message"]["type"] == "human"
    assert run.context["generate_title"] is True
    assert run.context["ui_context"]["workspace"]["id"] == workspace.id


@pytest.mark.django_db
def test_a_refused_run_leaves_no_message(send):
    chat_uuid = uuid4()
    assert send("One", chat_uuid).status_code == 201

    response = send("Two", chat_uuid)

    assert response.status_code == 409
    assert response.json()["error"] == "ERROR_CHAT_RUN_IN_PROGRESS"
    assert AssistantChatMessage.objects.count() == 1


@pytest.mark.django_db
def test_a_user_can_only_have_a_few_active_runs(send):
    assert send().status_code == 201
    assert send().status_code == 201

    response = send()

    assert response.status_code == 429
    assert response.json()["error"] == "ERROR_CHAT_RUN_LIMIT"
    assert AssistantChat.objects.count() == 2


@pytest.mark.django_db
def test_a_chat_of_someone_else_does_not_exist(
    send, data_fixture, api_client, workspace
):
    other, other_token = data_fixture.create_user_and_token(workspace=workspace)
    chat = AssistantChat.objects.create(user=other, workspace=workspace)

    response = send("Hi", chat.uuid)
    assert response.status_code == 404
    assert response.json()["error"] == "ERROR_ASSISTANT_CHAT_DOES_NOT_EXIST"

    url = f"/api/assistant/chat/{chat.uuid}/messages/"
    assert api_client.get(url).status_code == 404
    assert api_client.delete(url).status_code == 404
    assert AssistantChat.objects.count() == 1


@pytest.mark.django_db
def test_a_chat_cannot_move_to_another_workspace(send, data_fixture, api_user):
    chat_uuid = uuid4()
    assert send("One", chat_uuid).status_code == 201
    other = data_fixture.create_workspace(user=api_user)

    response = send("Two", chat_uuid, other)

    assert response.status_code == 404


@pytest.mark.django_db
def test_only_members_can_send(send, data_fixture):
    stranger_workspace = data_fixture.create_workspace()

    response = send("Hi", workspace_=stranger_workspace)

    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"


@pytest.mark.django_db
def test_a_blank_message_is_rejected(send):
    response = send("")

    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"


@pytest.mark.django_db
def test_sending_needs_a_model(send, settings):
    settings.BASEROW_ASSISTANT_LLM_MODEL = ""

    response = send()

    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_ASSISTANT_CONFIGURED_MODEL_NOT_AVAILABLE"
    assert not AssistantChat.objects.exists()


@pytest.mark.django_db
def test_sending_is_refused_while_the_assistant_is_disabled(
    send, workspace, data_fixture
):
    from baserow.core.ai_provider.models import AIProviderFeatureSetting

    AIProviderFeatureSetting.objects.create(
        workspace=workspace, feature_type="kuma", model=None, is_enabled=False
    )

    response = send()

    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_ASSISTANT_MODEL_DISABLED"


@pytest.mark.django_db
def test_chats_are_listed_per_workspace_for_their_owner(
    send, api_client, data_fixture, api_user, workspace
):
    other_workspace = data_fixture.create_workspace(user=api_user)
    first, second, elsewhere = uuid4(), uuid4(), uuid4()
    for chat_uuid, target in [
        (first, workspace),
        (second, workspace),
        (elsewhere, other_workspace),
    ]:
        run_id = send("Hi " + str(chat_uuid)[:4], chat_uuid, target).json()["run"]["id"]
        run_answer(run_id)
    AssistantChat.objects.create(user=api_user, workspace=workspace, title="Empty")
    someone_else = data_fixture.create_user()
    AssistantChat.objects.create(
        user=someone_else, workspace=workspace, title="Not mine"
    )

    response = api_client.get(f"/api/assistant/chat/?workspace_id={workspace.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    assert [chat["uuid"] for chat in body["results"]] == [str(second), str(first)]
    assert set(body["results"][0]) == {
        "uuid",
        "chat_id",
        "user_id",
        "workspace_id",
        "title",
        "created_on",
        "updated_on",
    }
    paged = api_client.get(
        f"/api/assistant/chat/?workspace_id={workspace.id}&limit=1&offset=1"
    ).json()
    assert [chat["uuid"] for chat in paged["results"]] == [str(first)]


@pytest.mark.django_db
def test_listing_needs_membership(api_client, api_user, data_fixture):
    other = data_fixture.create_workspace()

    response = api_client.get(f"/api/assistant/chat/?workspace_id={other.id}")

    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"
    assert (
        api_client.get("/api/assistant/chat/?workspace_id=999999").json()["error"]
        == "ERROR_GROUP_DOES_NOT_EXIST"
    )


@pytest.mark.django_db
def test_the_snapshot_shows_the_active_and_the_latest_run(send, api_client):
    chat_uuid = uuid4()
    run_id = send("Hello there", chat_uuid).json()["run"]["id"]
    url = f"/api/assistant/chat/{chat_uuid}/messages/"

    queued = api_client.get(url).json()
    assert queued["active_run"]["id"] == run_id
    assert queued["latest_run"]["id"] == run_id
    assert [message["type"] for message in queued["messages"]] == ["human"]

    run_answer(run_id)
    done = api_client.get(url).json()

    assert done["active_run"] is None
    assert done["latest_run"]["status"] == "completed"
    assert done["latest_run"]["message"]["content"] == "Hello from Kuma"
    assert done["chat_title"]
    assert [message["type"] for message in done["messages"]] == ["human", "ai/message"]
    assert done["messages"][1]["can_submit_feedback"] is True


@pytest.mark.django_db
def test_cancelling_stops_the_active_run_and_is_a_no_op_without_one(send, api_client):
    chat_uuid = uuid4()
    url = f"/api/assistant/chat/{chat_uuid}/messages/"
    run_id = send("Hello", chat_uuid).json()["run"]["id"]

    assert api_client.delete(url).status_code == 204

    run = ChatRun.objects.get(id=run_id)
    assert run.status == "cancelled"
    assert api_client.delete(url).status_code == 204
    assert (
        api_client.delete(f"/api/assistant/chat/{chat_uuid}/cancel/").status_code == 204
    )
    message = AssistantChatMessage.objects.get(role="ai")
    assert message.artifacts["run"]["status"] == "cancelled"


@pytest.mark.django_db
def test_feedback_can_be_given_changed_and_cleared(send, api_client, data_fixture):
    chat_uuid = uuid4()
    run_answer(send("Hello", chat_uuid).json()["run"]["id"])
    answer = AssistantChatMessage.objects.get(role="ai")
    human = AssistantChatMessage.objects.get(role="human")
    url = f"/api/assistant/messages/{answer.id}/feedback/"

    assert (
        api_client.put(url, {"sentiment": "LIKE", "feedback": "Great"}).status_code
        == 204
    )
    prediction = AssistantChatPrediction.objects.get()
    assert (prediction.human_sentiment, prediction.human_feedback) == (1, "")

    api_client.put(url, {"sentiment": "DISLIKE", "feedback": "Too long"})
    prediction.refresh_from_db()
    assert (prediction.human_sentiment, prediction.human_feedback) == (-1, "Too long")
    snapshot = api_client.get(f"/api/assistant/chat/{chat_uuid}/messages/").json()
    assert snapshot["messages"][1]["human_sentiment"] == "DISLIKE"

    api_client.put(url, {"sentiment": None})
    prediction.refresh_from_db()
    assert (prediction.human_sentiment, prediction.human_feedback) == (None, "")

    response = api_client.put(
        f"/api/assistant/messages/{human.id}/feedback/", {"sentiment": "LIKE"}
    )
    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_CANNOT_SUBMIT_MESSAGE_FEEDBACK"


@pytest.mark.django_db
def test_only_the_owner_can_rate(send, api_client, data_fixture, workspace):
    chat_uuid = uuid4()
    run_answer(send("Hello", chat_uuid).json()["run"]["id"])
    answer = AssistantChatMessage.objects.get(role="ai")
    _, token = data_fixture.create_user_and_token(workspace=workspace)
    api_client.credentials(HTTP_AUTHORIZATION=f"JWT {token}")

    response = api_client.put(
        f"/api/assistant/messages/{answer.id}/feedback/", {"sentiment": "LIKE"}
    )

    assert response.status_code == 404
    assert AssistantChatPrediction.objects.get().human_sentiment is None
