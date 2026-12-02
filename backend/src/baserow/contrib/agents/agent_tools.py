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
        row_id = arguments["row_id"]
        table, details = table_reference(ctx, arguments["table_id"])
        label = row_names(ctx, table, [row_id]).get(row_id) if table else None
        details["row"] = label or row_id
        return StepPreview(details)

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
        table, details = table_reference(ctx, arguments["table_id"])
        preview = StepPreview(details, "comments")
        shown = preview.cut_items(arguments["comments"])
        labels = {}
        if table:
            labels = row_names(ctx, table, [entry["row_id"] for entry in shown])
        preview.items = []
        for entry in shown:
            row_id = entry["row_id"]
            preview.items.append(
                {"row": labels.get(row_id, row_id), "text": entry["text"]}
            )
        return preview

    def get_step_facts(
        self, ctx: ToolContext, arguments: dict[str, Any], result: Any
    ) -> dict[str, Any]:
        return {"count": len(result["created_comments"])}
