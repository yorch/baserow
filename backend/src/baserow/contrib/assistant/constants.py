ASSISTANT_RUN_TYPE = "assistant"
ASSISTANT_PRODUCT_NAME = "Kuma"

# Error codes of a run, added to the ones of the chat run engine.
ASSISTANT_MODEL_UNAVAILABLE = "model_unavailable"
ASSISTANT_ACCESS_LOST = "access_lost"
# The codes of a run that never reached the model, so nothing was changed.
NOTHING_RAN_ERROR_CODES = frozenset(
    {"not_started", ASSISTANT_MODEL_UNAVAILABLE, ASSISTANT_ACCESS_LOST}
)

# Event kinds the assistant adds to the ones of the chat run engine.
ASSISTANT_EVENT_NAVIGATION = "navigation"
ASSISTANT_EVENT_TITLE = "chat.title"

UNFINISHED_ANSWER = (
    "I couldn't finish my answer, but some changes may already have been made. "
    "Please check them, then tell me how to continue."
)
NOT_STARTED_ANSWER = "I couldn't start working on this message, so nothing changed."

HISTORY_WINDOW = 20
MESSAGES_PAGE_SIZE = 100
CHAT_LIST_PAGE_SIZE = 100
PROVISIONAL_TITLE_LENGTH = 60
TITLE_MAX_LENGTH = 50
MESSAGE_MAX_LENGTH = 10_000
TAB_ID_MAX_LENGTH = 64
PREDICTION_RETENTION_DAYS = 30

TOOL_RETRIES = 3
REQUEST_LIMIT = 60

# Where the model of the assistant comes from.
MODEL_SOURCE_DATABASE = "database"
MODEL_SOURCE_LEGACY = "legacy"
MODEL_SOURCE_DISABLED = "disabled"
MODEL_SOURCE_UNAVAILABLE = "unavailable"

NAVIGATE_TOOL_NAME = "navigate"
ASK_USER_TOOL_NAME = "ask_user"
