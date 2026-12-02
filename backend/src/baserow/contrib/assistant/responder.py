import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from loguru import logger
from pydantic_ai import Agent, AgentRunResultEvent, RunContext
from pydantic_ai.messages import (
    AgentStreamEvent,
    FunctionToolCallEvent,
    ModelMessage,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
)
from pydantic_ai.models import Model
from pydantic_ai.run import AgentRunResult
from pydantic_ai.toolsets import FunctionToolset, WrapperToolset
from pydantic_ai.toolsets.abstract import ToolsetTool
from pydantic_ai.usage import UsageLimits

from baserow.core.chat_runs.constants import ChatRunErrorCode, ChatRunStopReason
from baserow.core.chat_runs.models import ChatRunStatus
from baserow.core.chat_runs.steps import ChatRunSteps
from baserow.core.chat_runs.types import ChatRunOutcome, ChatRunStep
from baserow.core.tools.errors import describe_failure
from baserow.core.utils import remove_null_characters

from .constants import (
    ASSISTANT_EVENT_TITLE,
    REQUEST_LIMIT,
    TITLE_MAX_LENGTH,
    TOOL_RETRIES,
)
from .prompts import TITLE_INSTRUCTIONS
from .tools import AssistantToolBox

if TYPE_CHECKING:
    from baserow.core.chat_runs.journal import ChatRunJournal


@dataclass
class AssistantRunResult:
    """What a run produced, saved with the answer."""

    text: str = ""
    steps: list[ChatRunStep] = field(default_factory=list)
    title: str = ""
    sources: list[str] = field(default_factory=list)


@dataclass
class _StopCheckedToolset(WrapperToolset[None]):
    """Checks the run is still going before each call, so none starts after Stop."""

    raise_if_stopping: Callable[[], Awaitable[None]]
    not_run: Callable[[str], None]

    async def call_tool(
        self,
        name: str,
        tool_args: dict[str, Any],
        ctx: RunContext[None],
        tool: ToolsetTool[None],
    ) -> Any:
        try:
            await self.raise_if_stopping()
        except asyncio.CancelledError:
            self.not_run(ctx.tool_call_id)
            raise
        return await super().call_tool(name, tool_args, ctx, tool)


def clean_title(raw: str) -> str:
    """
    :param raw: What the model wrote as a title.
    :return: The title without a heading mark, a ``Title:`` label, quotes or
        bold, cut to the longest title.
    """

    title = raw.strip().splitlines()[0] if raw.strip() else ""
    title = re.sub(r"^#+\s*", "", title)
    title = re.sub(r"^title\s*:\s*", "", title, flags=re.IGNORECASE)
    title = title.replace("**", "").strip().strip("\"'“”‘’").strip()
    return title[:TITLE_MAX_LENGTH]


class AssistantResponder:
    """Streams the answer to one message into a run's journal."""

    def __init__(
        self,
        journal: "ChatRunJournal",
        model: Model,
        model_settings: dict,
        title_model_settings: dict,
        toolbox: AssistantToolBox,
        instructions: str,
        prompt: str,
        history: list[ModelMessage],
        generate_title: bool,
    ) -> None:
        self._journal = journal
        self._model = model
        self._model_settings = model_settings
        self._title_model_settings = title_model_settings
        self._toolbox = toolbox
        self._instructions = instructions
        self._prompt = prompt
        self._history = history
        self._generate_title = generate_title
        self._steps = ChatRunSteps(journal, toolbox.describe_call)
        self._parts: dict[int, str] = {}
        self._text = ""
        self._result: AgentRunResult | None = None
        self._title = ""

    async def answer(self) -> ChatRunOutcome:
        """
        :return: How the run ended, with its text and steps. It stops when the
            journal asks for it, letting running tools finish.
        """

        self._steps.start()
        work = asyncio.create_task(self._stream())
        stop = asyncio.create_task(self._journal.wait_for_stop())
        try:
            await asyncio.wait({work, stop}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            work.cancel()
            stop.cancel()
            await asyncio.gather(work, stop, return_exceptions=True)
        return self._outcome(work)

    async def _stream(self) -> None:
        agent = Agent(
            instructions=self._instructions,
            output_type=str,
            retries=TOOL_RETRIES,
        )
        agent.instrument = False
        toolset = _StopCheckedToolset(
            FunctionToolset(self._toolbox.get_tools()),
            self._journal.raise_if_stopping,
            self._steps.not_run,
        )
        async with self._model:
            async with agent.run_stream_events(
                self._prompt,
                message_history=self._history,
                model=self._model,
                model_settings=self._model_settings,
                usage_limits=UsageLimits(request_limit=REQUEST_LIMIT),
                toolsets=[toolset],
            ) as events:
                async for event in events:
                    self._on_event(event)
            if self._generate_title and self._result and self._result.output.strip():
                await self._write_title()

    async def _write_title(self) -> None:
        """Name the chat after its first message. A failure leaves it unnamed."""

        try:
            agent = Agent(instructions=TITLE_INSTRUCTIONS, output_type=str)
            agent.instrument = False
            result = await agent.run(
                self._prompt,
                model=self._model,
                model_settings=self._title_model_settings,
            )
        except Exception as exc:
            logger.warning("Assistant title failed ({})", describe_failure(exc))
            return
        self._title = clean_title(result.output)
        if self._title:
            self._journal.emit(ASSISTANT_EVENT_TITLE, {"title": self._title})

    def _on_event(self, event: AgentStreamEvent | AgentRunResultEvent) -> None:
        self._steps.on_event(event)
        match event:
            case AgentRunResultEvent(result=result):
                self._result = result
                return
            case FunctionToolCallEvent():
                # Text before a call is narration: the next response is the answer.
                self._parts = {}
            case PartStartEvent(index=index, part=TextPart(content=content)):
                self._parts[index] = content
            case PartDeltaEvent(index=index, delta=TextPartDelta(content_delta=delta)):
                self._parts[index] = self._parts.get(index, "") + delta
            case _:
                return
        self._text = "".join(self._parts[index] for index in sorted(self._parts))
        self._journal.emit_text(self._text)

    def _outcome(self, work: asyncio.Task) -> ChatRunOutcome:
        steps = self._steps.finish()
        done = self._result is not None and bool(self._result.output.strip())
        text = remove_null_characters(self._result.output) if done else self._text
        result = AssistantRunResult(text=text, steps=steps, title=self._title)
        if done:
            return ChatRunOutcome(ChatRunStatus.COMPLETED, result=result)
        if self._journal.stop_reason == ChatRunStopReason.CANCELLED:
            return ChatRunOutcome(ChatRunStatus.CANCELLED, result=result)
        if self._journal.stop_reason == ChatRunStopReason.TIMEOUT:
            return ChatRunOutcome(
                ChatRunStatus.FAILED, ChatRunErrorCode.TIMEOUT, result
            )
        error = None if work.cancelled() else work.exception()
        if error is not None:
            logger.error(
                "Assistant run {} failed: {}",
                self._journal.run.id,
                describe_failure(error),
            )
        return ChatRunOutcome(ChatRunStatus.FAILED, ChatRunErrorCode.FAILED, result)
