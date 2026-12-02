"""The row comment tools an agent can call."""

from typing import Any

from baserow.contrib.agent.database_previews import (
    row_names,
    table_reference,
)
from baserow.contrib.agent.previews import StepPreview
from baserow.contrib.agent.registries import AgentToolNeeds
from baserow.contrib.agent.tool_types import DatabaseAgentToolType
from baserow.contrib.row_comments import tools
from baserow.core.tools import ToolContext


class ListRowCommentsAgentToolType(DatabaseAgentToolType):
    type = "list_row_comments"
    needs = AgentToolNeeds.COMMENT
    function = tools.list_row_comments
    requires = ("list_table_rows",)

    def get_step_preview(
        self, ctx: ToolContext, arguments: dict[str, Any]
    ) -> StepPreview:
        table, reference = table_reference(ctx, arguments["table_id"])
        names = row_names(ctx, table, [arguments["row_id"]]) if table else {}
        row = names.get(arguments["row_id"])
        return StepPreview({**reference, "row": row or arguments["row_id"]})

    def get_step_facts(
        self, ctx: ToolContext, arguments: dict[str, Any], result: Any
    ) -> dict[str, Any]:
        return {"count": len(result["comments"])}


class SearchRowCommentsAgentToolType(DatabaseAgentToolType):
    type = "search_row_comments"
    needs = AgentToolNeeds.COMMENT
    function = tools.search_row_comments
    requires = ("list_databases",)

    def get_step_facts(
        self, ctx: ToolContext, arguments: dict[str, Any], result: Any
    ) -> dict[str, Any]:
        return {"count": len(result["comments"])}


class CreateRowCommentsAgentToolType(DatabaseAgentToolType):
    type = "create_row_comments"
    needs = AgentToolNeeds.COMMENT
    function = tools.create_row_comments
    requires = ("list_table_rows",)
    changes_data = True
    step_count_argument = "comments"

    def get_step_preview(
        self, ctx: ToolContext, arguments: dict[str, Any]
    ) -> StepPreview:
        table, reference = table_reference(ctx, arguments["table_id"])
        preview = StepPreview(reference, "comments")
        comments = preview.cut_items(arguments["comments"])
        names = (
            row_names(ctx, table, [comment["row_id"] for comment in comments])
            if table
            else {}
        )
        preview.items = [
            {
                "row": names.get(comment["row_id"], comment["row_id"]),
                "text": comment["text"],
            }
            for comment in comments
        ]
        return preview

    def get_step_facts(
        self, ctx: ToolContext, arguments: dict[str, Any], result: Any
    ) -> dict[str, Any]:
        return {"count": len(result["created_comments"])}
