"""
The tools of the assistant. There is no catalogue of its own: every tool the MCP
server offers a workspace endpoint (a ``FunctionMCPTool`` of the core registry) is
offered to the model too, so both clients stay in step. Only the tools that make
sense inside the chat panel are added: ``navigate`` and ``ask_user``.
"""

import asyncio
import inspect
import json
from typing import Annotated, Any, Literal, get_type_hints

from django.conf import settings

from asgiref.sync import sync_to_async
from loguru import logger
from pydantic import Field
from pydantic_ai import RunContext, Tool, ToolReturn

from baserow.core.action.context import undo_redo_session
from baserow.core.cache import local_cache
from baserow.core.chat_runs.constants import ChatRunEventKind
from baserow.core.chat_runs.steps import tool_failure
from baserow.core.chat_runs.tool_input import tool_input_preview
from baserow.core.db import with_usable_db_connection
from baserow.core.mcp.constants import SCOPE_WORKSPACE
from baserow.core.mcp.registries import (
    DomainFunctionMCPTool,
    FunctionMCPTool,
    mcp_tool_registry,
)
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import classify_tool_error, describe_failure
from baserow.core.tools.results import fit_result

from .constants import (
    ASK_USER_TOOL_NAME,
    ASSISTANT_EVENT_NAVIGATION,
    NAVIGATE_TOOL_NAME,
)


def get_shared_tools() -> list[FunctionMCPTool]:
    """
    :return: The shared tools the assistant offers: the enabled workspace tools of
        the MCP registry that a deliberate choice doesn't hold back. Tools that
        change data are only offered when `BASEROW_ASSISTANT_ALLOW_WRITE_TOOLS` is
        on, since a run has no step where the user approves a change.
    """

    allow_writes = settings.BASEROW_ASSISTANT_ALLOW_WRITE_TOOLS
    return [
        tool
        for tool in mcp_tool_registry.get_enabled_tools(SCOPE_WORKSPACE)
        if isinstance(tool, FunctionMCPTool)
        and not tool.off_by_default
        and (tool.read_only or allow_writes)
    ]


async def _shield(work) -> Any:
    """Wait for a tool's side effects before acknowledging a cancellation."""

    running = asyncio.ensure_future(work)
    try:
        return await asyncio.shield(running)
    except asyncio.CancelledError:
        await asyncio.wait({running})
        raise


class AssistantToolBox:
    """The tools of one run, acting for the user who sent the message."""

    def __init__(
        self,
        user,
        workspace,
        journal,
        session_id: str | None,
        action_group_id: str,
        origin_tab_id: str = "",
    ) -> None:
        """
        :param user: Who the tools act for: their permissions apply.
        :param workspace: The workspace of the chat.
        :param journal: Receives progress and navigation, and tells to stop.
        :param session_id: The undo session of the tab that sent the message.
        :param action_group_id: The undo group of everything this run does.
        :param origin_tab_id: The tab that sent the message, the only one that
            follows a navigation.
        """

        self.user = user
        self.workspace = workspace
        self.journal = journal
        self.session_id = session_id
        self.action_group_id = action_group_id
        self.origin_tab_id = origin_tab_id
        self.shared = {tool.type: tool for tool in get_shared_tools()}
        self.questions: list[str] = []

    def describe_call(self, name: str, arguments: dict) -> dict | None:
        """
        :param name: The called tool.
        :param arguments: Its arguments.
        :return: Whether the call changes data and its readable input, or None
            for a tool this run doesn't offer.
        """

        if name in self.shared:
            return {
                "changes_data": not self.shared[name].read_only,
                "input": tool_input_preview(arguments),
            }
        if name in (NAVIGATE_TOOL_NAME, ASK_USER_TOOL_NAME):
            return {"changes_data": False, "input": tool_input_preview(arguments)}
        return None

    def get_tools(self) -> list[Tool]:
        return [
            *(self._shared_tool(tool) for tool in self.shared.values()),
            self._navigate_tool(),
            self._ask_user_tool(),
        ]

    def _context(self) -> ToolContext:
        def update_status(message: str) -> None:
            self.journal.emit(ChatRunEventKind.PROGRESS, {"text": message})

        return ToolContext(
            user=self.user,
            workspace=self.workspace,
            update_status=update_status,
            timezone=self.user.profile.timezone,
            is_cancelled=self.journal.stop_requested.is_set,
        )

    @with_usable_db_connection
    def _call_shared(self, tool: FunctionMCPTool, arguments: dict[str, Any]):
        """
        Run a shared tool on a worker thread, and answer a failure with an error
        the model can read and recover from instead of failing the run.
        """

        function = type(tool).function
        try:
            with local_cache.context():
                with undo_redo_session(
                    self.user, self.session_id, self.action_group_id
                ):
                    if isinstance(tool, DomainFunctionMCPTool):
                        from baserow.core.tools.domain import domain_errors

                        with domain_errors():
                            result = function(self._context(), **arguments)
                    else:
                        result = function(self._context(), **arguments)
            if not isinstance(result, str):
                result = fit_result(result, settings.BASEROW_MCP_MAX_RESPONSE_CHARS)
                # Fails here, not in the model's request, when it isn't JSON.
                json.dumps(result)
            return ToolReturn(return_value=result)
        except Exception as exc:
            error = classify_tool_error(exc)
            if error.message is None:
                logger.error(
                    "Assistant tool {} failed ({})", tool.type, describe_failure(exc)
                )
            return tool_failure(error)

    def _shared_tool(self, tool: FunctionMCPTool) -> Tool:
        function = type(tool).function
        hints = get_type_hints(function, include_extras=True)
        parameters = [
            parameter.replace(kind=inspect.Parameter.KEYWORD_ONLY)
            for parameter in list(inspect.signature(function).parameters.values())[1:]
        ]

        async def call(run_ctx: RunContext, **arguments: Any) -> Any:
            return await _shield(sync_to_async(self._call_shared)(tool, arguments))

        run_parameter = inspect.Parameter(
            "run_ctx", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=RunContext
        )
        call.__signature__ = inspect.Signature([run_parameter, *parameters])
        call.__annotations__ = {
            "run_ctx": RunContext,
            **{parameter.name: hints[parameter.name] for parameter in parameters},
        }
        return Tool(
            call,
            takes_ctx=True,
            name=tool.type,
            description=function.__doc__,
            sequential=not tool.read_only,
        )

    def _navigate_tool(self) -> Tool:
        async def navigate(
            type: Annotated[
                Literal[
                    "database-table",
                    "database-view",
                    "database-dashboard",
                    "automation-workflow",
                    "application-page",
                    "application",
                ],
                Field(description="What to open."),
            ],
            database_id: int | None = None,
            table_id: int | None = None,
            view_id: int | None = None,
            builder_id: int | None = None,
            page_id: int | None = None,
            automation_id: int | None = None,
            workflow_id: int | None = None,
            dashboard_id: int | None = None,
            application_id: int | None = None,
        ) -> str:
            """
            Open an object in the user's screen after you created or looked up
            it, so they can see it. It changes no data. Only use real IDs you got
            from other tools or from the UI context.
            """

            location = {
                key: value
                for key, value in {
                    "type": type,
                    "database_id": database_id,
                    "table_id": table_id,
                    "view_id": view_id,
                    "builder_id": builder_id,
                    "page_id": page_id,
                    "automation_id": automation_id,
                    "workflow_id": workflow_id,
                    "dashboard_id": dashboard_id,
                    "application_id": application_id,
                }.items()
                if value is not None
            }
            self.journal.emit(
                ASSISTANT_EVENT_NAVIGATION,
                {"location": location, "origin_tab_id": self.origin_tab_id},
            )
            return "The user's screen now shows it."

        return Tool(navigate, name=NAVIGATE_TOOL_NAME)

    def _ask_user_tool(self) -> Tool:
        async def ask_user(
            question: Annotated[
                str,
                Field(
                    min_length=1,
                    max_length=1000,
                    description="One question, with the context needed to answer it.",
                ),
            ],
        ) -> str:
            """
            Ask the user one clarifying question, only when data you can't find
            out yourself is missing. Then end your turn with that question as
            your answer, and wait for their reply.
            """

            self.questions.append(question)
            return "Now end your turn: your answer is the question for the user."

        return Tool(ask_user, name=ASK_USER_TOOL_NAME)


def get_tool_names() -> list[str]:
    """:return: The names of the shared tools the assistant offers."""

    return [tool.type for tool in get_shared_tools()]
