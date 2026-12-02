# The scope of an MCP endpoint and of the tools it may use. A workspace endpoint is
# bound to one user and one workspace. An admin (staff) endpoint has no workspace and
# acts as a staff user on the whole instance. The two never share tools.
SCOPE_WORKSPACE = "workspace"
SCOPE_ADMIN = "admin"

# The tools that were enabled on develop on 2026-10-19. An endpoint without an
# allow-list (``allowed_tools is None``) may use exactly these tools, so newly added
# tools never reach existing endpoints without an explicit grant.
LEGACY_DEFAULT_TOOLS = [
    "list_databases",
    "list_tables",
    "get_table_schema",
    "list_table_rows",
    "create_rows",
    "update_rows",
    "delete_rows",
]

LOCKED_MESSAGE = "Something else is changing the same data. Try again in a moment."
