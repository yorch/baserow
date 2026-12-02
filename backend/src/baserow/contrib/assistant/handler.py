import re
from typing import Any
from uuid import UUID, uuid4

from django.contrib.auth.models import AbstractUser
from django.db import DEFAULT_DB_ALIAS, IntegrityError, transaction
from django.db.models import Exists, OuterRef, QuerySet

from baserow.core.chat_runs.constants import ChatRunErrorCode
from baserow.core.chat_runs.handler import ChatRunHandler
from baserow.core.chat_runs.models import ChatRun, ChatRunStatus
from baserow.core.chat_runs.service import serialize_run
from baserow.core.models import Workspace

from .constants import (
    ASSISTANT_RUN_TYPE,
    MESSAGES_PAGE_SIZE,
    NOT_STARTED_ANSWER,
    NOTHING_RAN_ERROR_CODES,
    PROVISIONAL_TITLE_LENGTH,
    UNFINISHED_ANSWER,
)
from .exceptions import (
    AssistantChatDoesNotExist,
    AssistantChatMessagePredictionDoesNotExist,
)
from .history import append_turn, dump_history, load_history
from .messages import serialize_message
from .models import AssistantChat, AssistantChatMessage, AssistantChatPrediction


def make_provisional_title(content: str) -> str:
    """
    :param content: The first message of a chat.
    :return: Its first characters on a single line, until a real title exists.
    """

    return re.sub(r"\s+", " ", content).strip()[:PROVISIONAL_TITLE_LENGTH]


class AssistantHandler:
    """Chats and messages of the assistant. It checks no permissions."""

    def get_chat(
        self, user: AbstractUser, chat_uuid: UUID, workspace: Workspace | None = None
    ) -> AssistantChat:
        """
        :param user: The owner of the chat.
        :param chat_uuid: The uuid the client gave the chat.
        :param workspace: The workspace the chat must belong to, if known.
        :return: The chat.
        :raises AssistantChatDoesNotExist: When it doesn't exist, belongs to
            another user, or to another workspace.
        """

        chats = AssistantChat.objects.using(DEFAULT_DB_ALIAS).filter(
            uuid=chat_uuid, user=user
        )
        if workspace is not None:
            chats = chats.filter(workspace=workspace)
        chat = chats.select_related("workspace").first()
        if chat is None:
            raise AssistantChatDoesNotExist()
        return chat

    def list_chats(self, user: AbstractUser, workspace: Workspace) -> QuerySet:
        """
        :return: The chats of the user in the workspace that have a title and
            messages, the most recently used first.
        """

        return (
            AssistantChat.objects.using(DEFAULT_DB_ALIAS)
            .filter(user=user, workspace=workspace)
            .exclude(title="")
            .filter(Exists(AssistantChatMessage.objects.filter(chat=OuterRef("pk"))))
            .order_by("-updated_on", "id")
        )

    def send_message(
        self,
        user: AbstractUser,
        workspace: Workspace,
        chat_uuid: UUID,
        content: str,
        ui_context: dict[str, Any],
        tab_id: str = "",
        client_session_id: str | None = None,
    ) -> tuple[ChatRun, AssistantChatMessage]:
        """
        Save the message and start the run that answers it, in one transaction: a
        refused run leaves no message, and no chat that was created for it.

        :param user: The sender.
        :param workspace: The workspace the chat is in.
        :param chat_uuid: The uuid of the chat, new or not.
        :param content: What the user wrote.
        :param ui_context: What the user looks at.
        :param tab_id: The tab that sent it.
        :param client_session_id: The undo session of that tab.
        :return: The queued run and the saved message.
        :raises AssistantChatDoesNotExist: When the uuid is another user's, or
            another workspace's.
        :raises ChatRunAlreadyActive: When the chat is still being answered.
        :raises ChatRunLimitReached: When the user has too many runs going.
        """

        with transaction.atomic():
            chat = self._get_or_create_chat(user, workspace, chat_uuid)
            self.repair_interrupted_turns(chat)
            title = make_provisional_title(content)
            generate_title = not chat.title or chat.title == title
            if not chat.title:
                chat.title = title
                chat.save(update_fields=["title", "updated_on"])
            message = AssistantChatMessage.objects.create(
                chat=chat, role=AssistantChatMessage.Role.HUMAN, content=content
            )
            run = ChatRunHandler().start_run(
                ASSISTANT_RUN_TYPE,
                chat.id,
                workspace,
                user,
                {
                    "human_message_id": message.id,
                    "client_session_id": client_session_id,
                    "action_group_id": str(uuid4()),
                    "ui_context": ui_context,
                    "origin_tab_id": tab_id,
                    "generate_title": generate_title,
                },
                {"human_message": serialize_message(message, chat.title)},
            )
        return run, message

    def _get_or_create_chat(
        self, user: AbstractUser, workspace: Workspace, chat_uuid: UUID
    ) -> AssistantChat:
        try:
            return self.get_chat(user, chat_uuid, workspace)
        except AssistantChatDoesNotExist:
            pass
        try:
            with transaction.atomic():
                return AssistantChat.objects.create(
                    uuid=chat_uuid, user=user, workspace=workspace
                )
        except IntegrityError:
            # The uuid exists, and the lookup above showed it is not this user's.
            raise AssistantChatDoesNotExist() from None

    def get_snapshot(self, chat: AssistantChat) -> dict[str, Any]:
        """
        :param chat: The chat to read.
        :return: Its title, latest messages and runs, consistent with each other.
        """

        with transaction.atomic():
            messages = list(
                AssistantChatMessage.objects.using(DEFAULT_DB_ALIAS)
                .filter(chat=chat)
                .order_by("-created_on", "-id")[:MESSAGES_PAGE_SIZE]
            )[::-1]
            predictions = {
                prediction.ai_response_id: prediction
                for prediction in AssistantChatPrediction.objects.filter(
                    ai_response__in=messages
                )
            }
            runs = ChatRun.objects.using(DEFAULT_DB_ALIAS).filter(
                run_type=ASSISTANT_RUN_TYPE, chat_id=chat.id
            )
            active_run = ChatRunHandler().get_active_run(ASSISTANT_RUN_TYPE, chat.id)
            latest_run = runs.order_by("-created_on").first()
        return {
            "chat_id": chat.id,
            "chat_title": chat.title,
            "messages": [
                serialize_message(message, chat.title, predictions.get(message.id))
                for message in messages
            ],
            "active_run": self.serialize_run(active_run),
            "latest_run": self.serialize_run(latest_run),
        }

    def serialize_run(self, run: ChatRun | None) -> dict | None:
        if run is None:
            return None
        return {
            **serialize_run(run),
            "human_message_id": run.context.get("human_message_id"),
        }

    def get_active_run(self, chat: AssistantChat) -> ChatRun | None:
        return ChatRunHandler().get_active_run(ASSISTANT_RUN_TYPE, chat.id)

    def set_feedback(
        self,
        user: AbstractUser,
        message_id: int,
        sentiment: str | None,
        feedback: str | None,
    ) -> AssistantChatPrediction:
        """
        :param user: The owner of the chat, the only one who may rate its answers.
        :param message_id: The answer to rate.
        :param sentiment: ``LIKE``, ``DISLIKE`` or None to clear the rating.
        :param feedback: What could be better, kept only for a dislike.
        :raises AssistantChatDoesNotExist: When the message is not in a chat of
            the user.
        :raises AssistantChatMessagePredictionDoesNotExist: When the message is
            not an answer that can be rated.
        """

        message = (
            AssistantChatMessage.objects.using(DEFAULT_DB_ALIAS)
            .filter(id=message_id, chat__user=user)
            .first()
        )
        if message is None:
            raise AssistantChatDoesNotExist()
        prediction = AssistantChatPrediction.objects.filter(ai_response=message).first()
        if prediction is None:
            raise AssistantChatMessagePredictionDoesNotExist()
        prediction.human_sentiment = {
            "LIKE": AssistantChatPrediction.Sentiment.LIKE,
            "DISLIKE": AssistantChatPrediction.Sentiment.DISLIKE,
        }.get(sentiment)
        prediction.human_feedback = (feedback or "") if sentiment == "DISLIKE" else ""
        prediction.save(update_fields=["human_sentiment", "human_feedback"])
        return prediction

    def get_chat_for_run(self, run: ChatRun) -> AssistantChat | None:
        return AssistantChat.objects.filter(id=run.chat_id).first()

    def close_unanswered_turn(
        self, chat: AssistantChat, human_message: AssistantChatMessage, answer: str
    ) -> None:
        """Tell the model how a turn ended that has no answer, once."""

        history = append_turn(
            load_history(chat.message_history), human_message.content, answer
        )
        chat.message_history = dump_history(history)
        chat.save(update_fields=["message_history"])

    def mark_interrupted(self, run: ChatRun) -> bool:
        """
        Make a started run that never saved an answer visible: the human message
        gets a warning and the model's history a turn that says changes may exist.
        Safe to call again.

        :return: Whether something was recorded.
        """

        with transaction.atomic():
            return self._mark_interrupted(run)

    def _mark_interrupted(self, run: ChatRun) -> bool:
        message = AssistantChatMessage.objects.filter(
            id=run.context.get("human_message_id")
        ).first()
        if message is None or message.artifacts.get("run_warning"):
            return False
        answered = AssistantChatMessage.objects.filter(
            chat_id=message.chat_id,
            role=AssistantChatMessage.Role.AI,
            id__gt=message.id,
        ).exists()
        if answered:
            return False
        chat = AssistantChat.objects.select_for_update().get(id=message.chat_id)
        code = run.error_code or ChatRunErrorCode.INTERRUPTED
        message.artifacts = {
            **message.artifacts,
            "run_warning": {"run_id": str(run.id), "error_code": str(code)},
        }
        message.save(update_fields=["artifacts", "updated_on"])
        self.close_unanswered_turn(
            chat,
            message,
            NOT_STARTED_ANSWER
            if code in NOTHING_RAN_ERROR_CODES
            else UNFINISHED_ANSWER,
        )
        return True

    def repair_interrupted_turns(self, chat: AssistantChat) -> None:
        """Close the earlier turns whose run started and died without an answer."""

        runs = ChatRun.objects.filter(
            run_type=ASSISTANT_RUN_TYPE,
            chat_id=chat.id,
            started_on__isnull=False,
            outcome__isnull=True,
            status__in=[ChatRunStatus.FAILED, ChatRunStatus.CANCELLED],
        ).order_by("created_on")
        for run in runs:
            self.mark_interrupted(run)
