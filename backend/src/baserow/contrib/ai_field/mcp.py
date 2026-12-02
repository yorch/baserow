from baserow.core.mcp.factory import DESTRUCTIVE_EDIT, build_tool_type

from . import tools

MCP_TOOL_TYPES = [
    # It overwrites the cells and calls the AI provider of the workspace.
    build_tool_type("database", DESTRUCTIVE_EDIT, "generate_ai_field_values", "Generate the values of an AI field", tools.generate_ai_field_values, open_world=True),
]  # fmt: skip
