from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from django.contrib.auth.models import AbstractUser
from django.utils import translation

from asgiref.sync import sync_to_async

from baserow.api.sessions import (
    set_client_undo_redo_action_group_id,
    set_untrusted_client_session_id,
)
from baserow.core.chat_runs.models import ChatRun, ChatRunStatus
from baserow.core.chat_runs.registries import ChatRunType
from baserow.core.chat_runs.steps import stop_running_steps
from baserow.core.chat_runs.stream import fold_output
from baserow.core.chat_runs.types import ChatRunOutcome
from baserow.core.exceptions import PermissionException
from baserow.core.generative_ai.model_profiles import TITLE

from .constants import (
    ASSISTANT_ACCESS_LOST,
    ASSISTANT_MODEL_UNAVAILABLE,
    ASSISTANT_RUN_TYPE,
    NOT_STARTED_ANSWER,
    NOTHING_RAN_ERROR_CODES,
    UNFINISHED_ANSWER,
)
from .exceptions import AssistantChatDoesNotExist, AssistantModelNotSupportedError
from .handler import AssistantHandler
from .history import append_turn, dump_history, load_history
from .messages import serialize_message
from .model import create_model, get_assistant_model
from .models import AssistantChat, AssistantChatMessage, AssistantChatPrediction
from .prompts import build_instructions
from .responder import AssistantResponder, AssistantRunResult
from .service import AssistantService
from .tools import AssistantToolBox

if TYPE_CHECKING:
    from baserow.core.chat_runs.journal import ChatRunJournal


class AssistantChatRunType(ChatRunType):
    """The assistant's answer to one message of a chat."""

    type = ASSISTANT_RUN_TYPE

    def _owns(self, user: AbstractUser, chat_id: int) -> AssistantChat | None:
        return (
            AssistantChat.objects.filter(id=chat_id, user=user)
            .select_related("workspace")
            .first()
        )

    def can_read(self, user: AbstractUser, run: ChatRun) -> bool:
        chat = self._owns(user, run.chat_id)
        return chat is not None and AssistantService().can_chat(user, chat.workspace)

    def can_cancel(self, user: AbstractUser, run: ChatRun) -> bool:
        return self.can_read(user, run)

    def can_follow_chat(self, user: AbstractUser, chat_id: int) -> bool:
        if not user.is_authenticated:
            return False
        return AssistantChat.objects.filter(
            id=chat_id,
            user=user,
            workspace__trashed=False,
            workspace__workspaceuser__user=user,
        ).exists()

    async def execute(self, run: ChatRun, journal: "ChatRunJournal") -> ChatRunOutcome:
        """Check access and the model again: both can change while the run waits."""

        try:
            prepared = await sync_to_async(self._prepare)(run, journal)
        except (AssistantChatDoesNotExist, PermissionException):
            return ChatRunOutcome(ChatRunStatus.FAILED, ASSISTANT_ACCESS_LOST)
        except AssistantModelNotSupportedError:
            return ChatRunOutcome(ChatRunStatus.FAILED, ASSISTANT_MODEL_UNAVAILABLE)
        user, responder = prepared
        with translation.override(user.profile.language):
            return await responder.answer()

    def _prepare(
        self, run: ChatRun, journal: "ChatRunJournal"
    ) -> tuple[AbstractUser, AssistantResponder]:
        context = run.context
        chat = (
            AssistantChat.objects.select_related("workspace", "user")
            .filter(id=run.chat_id)
            .first()
        )
        if chat is None:
            raise AssistantChatDoesNotExist()
        user, workspace = chat.user, chat.workspace
        AssistantService().check_can_chat(user, workspace)
        human = AssistantChatMessage.objects.filter(
            id=context["human_message_id"]
        ).first()
        if human is None:
            raise AssistantChatDoesNotExist()
        assistant_model = get_assistant_model(workspace)

        set_untrusted_client_session_id(user, context.get("client_session_id"))
        set_client_undo_redo_action_group_id(user, context["action_group_id"])
        # So that the tab that sent the message gets the realtime updates too.
        user.web_socket_id = None
        ui_context = context.get("ui_context") or {}
        user_timezone = ui_context.get("timezone") or "UTC"
        user.profile.timezone = user_timezone

        model, model_settings = create_model(workspace, assistant_model)
        _, title_settings = create_model(workspace, assistant_model, TITLE)
        toolbox = AssistantToolBox(
            user,
            workspace,
            journal,
            context.get("client_session_id"),
            context["action_group_id"],
            context.get("origin_tab_id", ""),
        )
        instructions = build_instructions(
            {
                **ui_context,
                "user": {
                    "id": user.id,
                    "name": user.first_name,
                    "email": user.email,
                },
            },
            workspace.name,
            datetime.now(timezone.utc),
            user_timezone,
        )
        responder = AssistantResponder(
            journal,
            model,
            model_settings,
            title_settings,
            toolbox,
            instructions,
            human.content,
            load_history(chat.message_history),
            bool(context.get("generate_title")),
        )
        return user, responder

    def persist_outcome(self, run: ChatRun, outcome: ChatRunOutcome) -> dict | None:
        return self._save_answer(
            run, outcome.status, outcome.error_code, outcome.result
        )

    def serialize_outcome(self, run: ChatRun) -> dict | None:
        """Read the saved answer again, since its rating and the title can change."""

        message_id = (run.outcome or {}).get("id")
        message = (
            AssistantChatMessage.objects.filter(id=message_id)
            .select_related("chat")
            .first()
            if message_id
            else None
        )
        if message is None:
            return run.outcome
        prediction = AssistantChatPrediction.objects.filter(ai_response=message).first()
        return serialize_message(message, message.chat.title, prediction)

    def on_run_lost(
        self, run: ChatRun, events: list[dict[str, Any]] | None = None
    ) -> dict | None:
        """Keep the text and steps the user already saw."""

        output = fold_output(events or [])
        return self._save_answer(
            run,
            run.status,
            run.error_code,
            AssistantRunResult(
                text=output["text"], steps=stop_running_steps(output["steps"])
            ),
        )

    def on_run_not_started(self, run: ChatRun) -> dict | None:
        return self._save_answer(run, run.status, run.error_code, None)

    def ensure_interruption_warning(self, run: ChatRun) -> None:
        AssistantHandler().mark_interrupted(run)

    def _save_answer(
        self,
        run: ChatRun,
        status: str,
        error_code: str,
        result: AssistantRunResult | None,
    ) -> dict | None:
        """
        Save the answer, the model's history and the title, in the transaction
        that ends the run.

        :return: The saved answer as clients show it, or None when the chat is
            gone.
        """

        chat = AssistantChat.objects.select_for_update().filter(id=run.chat_id).first()
        human = AssistantChatMessage.objects.filter(
            id=run.context.get("human_message_id")
        ).first()
        if chat is None or human is None:
            return None
        completed = status == ChatRunStatus.COMPLETED
        text = result.text if result else ""
        artifacts: dict[str, Any] = {}
        if result and result.steps:
            artifacts["steps"] = result.steps
        if result and result.sources:
            artifacts["sources"] = result.sources
        if not completed:
            artifacts["run"] = {"status": str(status), "error_code": str(error_code)}
        message = AssistantChatMessage.objects.create(
            chat=chat,
            role=AssistantChatMessage.Role.AI,
            content=text,
            artifacts=artifacts,
            action_group_id=run.context.get("action_group_id"),
        )
        prediction = None
        if completed and text:
            prediction = AssistantChatPrediction.objects.create(
                human_message=human, ai_response=message, prediction={"answer": text}
            )
        if completed and text:
            answer = text
        elif error_code in NOTHING_RAN_ERROR_CODES or (
            status == ChatRunStatus.CANCELLED and not (result and result.steps)
        ):
            answer = NOT_STARTED_ANSWER
        else:
            answer = f"{text}\n\n{UNFINISHED_ANSWER}".strip()
        chat.message_history = dump_history(
            append_turn(load_history(chat.message_history), human.content, answer)
        )
        if result and result.title:
            chat.title = result.title
        chat.save(update_fields=["message_history", "title", "updated_on"])
        return serialize_message(message, chat.title, prediction)
