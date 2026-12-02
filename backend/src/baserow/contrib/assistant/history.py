"""
What the model remembers of a chat. Older turns are kept compact: the request of
the user and the final answer, without the tool traffic in between, so a long chat
stays within the model's context.
"""

from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)

from .constants import HISTORY_WINDOW


def load_history(raw: bytes | memoryview | None) -> list[ModelMessage]:
    """
    :param raw: The history as ``dump_history`` saved it, if any.
    :return: The messages, none when there is no history or it can't be read.
    """

    if not raw:
        return []
    try:
        return ModelMessagesTypeAdapter.validate_json(bytes(raw))
    except ValueError:
        return []


def dump_history(messages: list[ModelMessage]) -> bytes:
    """
    :param messages: The messages to keep.
    :return: Their serialized form for the chat's ``message_history``.
    """

    return ModelMessagesTypeAdapter.dump_json(messages)


def append_turn(
    messages: list[ModelMessage], prompt: str, answer: str
) -> list[ModelMessage]:
    """
    :param messages: The history before the turn.
    :param prompt: What the user asked.
    :param answer: What the assistant answered, or why it couldn't.
    :return: The history with the turn, cut to the window of the latest messages,
        always starting with a request of the user.
    """

    messages = [
        *messages,
        ModelRequest(parts=[UserPromptPart(content=prompt)]),
        ModelResponse(parts=[TextPart(content=answer)]),
    ]
    messages = messages[-HISTORY_WINDOW:]
    while messages and not isinstance(messages[0], ModelRequest):
        messages = messages[1:]
    return messages
