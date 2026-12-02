from .models import AssistantChat, AssistantChatMessage, AssistantChatPrediction


def serialize_message(
    message: AssistantChatMessage,
    chat_title: str = "",
    prediction: AssistantChatPrediction | None = None,
) -> dict:
    """
    :param message: The saved message.
    :param chat_title: The current title of the chat.
    :param prediction: The prediction of an AI message, which holds its rating.
    :return: The message as clients show it, JSON serializable.
    """

    data = {
        "id": message.id,
        "content": message.content,
        "timestamp": message.created_on.isoformat(),
    }
    if message.role == AssistantChatMessage.Role.HUMAN:
        warning = message.artifacts.get("run_warning")
        return {
            "type": "human",
            **data,
            **({"run_warning": warning} if warning else {}),
        }
    run = message.artifacts.get("run") or {}
    return {
        "type": "ai/message",
        **data,
        "sources": message.artifacts.get("sources", []),
        "steps": message.artifacts.get("steps", []),
        "action_group_id": str(message.action_group_id)
        if message.action_group_id
        else None,
        "can_submit_feedback": prediction is not None,
        "human_sentiment": prediction.get_sentiment_name() if prediction else None,
        "run_status": run.get("status"),
        "error_code": run.get("error_code", ""),
        "chat_title": chat_title,
    }


def serialize_chat_message(message: AssistantChatMessage, chat: AssistantChat) -> dict:
    """Like ``serialize_message``, looking up what it needs."""

    prediction = AssistantChatPrediction.objects.filter(ai_response=message).first()
    return serialize_message(message, chat.title, prediction)
