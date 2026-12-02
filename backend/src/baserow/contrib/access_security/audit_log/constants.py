ACTOR_TYPE_DEFAULT = "auth.User"

COMMAND_DO = "DO"
COMMAND_UNDO = "UNDO"
COMMAND_REDO = "REDO"
COMMAND_TYPE_CHOICES = [
    (COMMAND_DO, "DONE"),
    (COMMAND_UNDO, "UNDONE"),
    (COMMAND_REDO, "REDONE"),
]

EXPORT_JOB_TYPE = "audit_log_export"
EXPORT_PAGE_SIZE = 2000
CLEANUP_BATCH_SIZE = 100_000

# The action types that don't belong to a single workspace.
WORKSPACE_LESS_ACTION_TYPES = (
    "delete_group",
    "order_groups",
    "delete_workspace",
    "order_workspaces",
)

# Column name and header, in export order.
EXPORT_COLUMNS = [
    ("workspace_name", "Group Name"),
    ("workspace_id", "Group ID"),
    ("type", "Action Type"),
    ("description", "Description"),
    ("timestamp", "Timestamp"),
    ("ip_address", "IP Address"),
    ("actor_type", "Actor Type"),
    ("actor_user_type", "Actor User Type"),
    ("actor_name", "Actor Name"),
    ("actor_id", "Actor ID"),
]
EXPORT_COLUMN_ALIASES = {"user_email": "actor_name", "user_id": "actor_id"}

MAX_SEARCH_DAYS = 90
