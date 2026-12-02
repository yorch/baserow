from typing import Any
from uuid import UUID

from django.contrib.auth.models import AbstractUser
from django.db.models import QuerySet

from baserow.core.chat_runs.handler import ChatRunHandler
from baserow.core.chat_runs.models import ChatRun
from baserow.core.exceptions import PermissionException
from baserow.core.handler import CoreHandler
from baserow.core.models import Workspace

from .handler import AssistantHandler
from .model import get_assistant_model
from .models import AssistantChat, AssistantChatPrediction
from .operations import ChatAssistantChatOperationType


class AssistantService:
    """The permission checked entry points of the assistant."""

    def __init__(self) -> None:
        self.handler = AssistantHandler()

    def check_can_chat(self, user: AbstractUser, workspace: Workspace) -> None:
        """
        :raises UserNotInWorkspace: When the user isn't a member.
        :raises PermissionException: When their role may not use the assistant.
        """

        CoreHandler().check_permissions(
            user,
            ChatAssistantChatOperationType.type,
            workspace=workspace,
            context=workspace,
        )

    def can_chat(self, user: AbstractUser, workspace: Workspace) -> bool:
        try:
            self.check_can_chat(user, workspace)
        except PermissionException:
            return False
        return True

    def list_chats(self, user: AbstractUser, workspace_id: int) -> QuerySet:
        workspace = CoreHandler().get_workspace(workspace_id)
        self.check_can_chat(user, workspace)
        return self.handler.list_chats(user, workspace)

    def get_chat(self, user: AbstractUser, chat_uuid: UUID) -> AssistantChat:
        chat = self.handler.get_chat(user, chat_uuid)
        self.check_can_chat(user, chat.workspace)
        return chat

    def get_snapshot(self, user: AbstractUser, chat_uuid: UUID) -> dict[str, Any]:
        return self.handler.get_snapshot(self.get_chat(user, chat_uuid))

    def send_message(
        self,
        user: AbstractUser,
        chat_uuid: UUID,
        content: str,
        ui_context: dict[str, Any],
        tab_id: str = "",
        client_session_id: str | None = None,
    ) -> tuple[ChatRun, Any]:
        """
        :param ui_context: What the user looks at. Its workspace is the one the
            message is sent in, and the one whose permissions are checked.
        """

        workspace = CoreHandler().get_workspace(ui_context["workspace"]["id"])
        self.check_can_chat(user, workspace)
        get_assistant_model(workspace)
        return self.handler.send_message(
            user,
            workspace,
            chat_uuid,
            content,
            ui_context,
            tab_id,
            client_session_id,
        )

    def cancel(self, user: AbstractUser, chat_uuid: UUID) -> None:
        """Stop the chat's active run. Nothing happens when there is none."""

        chat = self.get_chat(user, chat_uuid)
        run = ChatRunHandler().get_active_run("assistant", chat.id)
        if run is not None:
            from baserow.core.chat_runs.service import ChatRunService

            ChatRunService().request_cancel(user, run.id)

    def set_feedback(
        self,
        user: AbstractUser,
        message_id: int,
        sentiment: str | None,
        feedback: str | None,
    ) -> AssistantChatPrediction:
        return self.handler.set_feedback(user, message_id, sentiment, feedback)
