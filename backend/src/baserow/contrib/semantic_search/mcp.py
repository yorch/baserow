from baserow.core.mcp.factory import DESTRUCTIVE_EDIT, EDIT, READ, build_tool_type

from . import tools

MCP_TOOL_TYPES = [
    build_tool_type("database", READ, "get_semantic_search_status", "Get the semantic search status of a table", tools.get_semantic_search_status),
    build_tool_type("database", READ, "semantic_search_rows", "Search rows by meaning", tools.semantic_search_rows),
    build_tool_type("database", DESTRUCTIVE_EDIT, "set_semantic_search", "Turn semantic search on or off for a field", tools.set_semantic_search),
    build_tool_type("database", EDIT, "reindex_semantic_search", "Index a field for semantic search again", tools.reindex_semantic_search),
]  # fmt: skip
