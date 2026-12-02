import re

TITLE_MAX_LENGTH = 160
WELCOME_TEXT_MAX_LENGTH = 2000
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 256
BUTTON_TEXT_MAX_LENGTH = 60
DEFAULT_BUTTON_TEXT = "Chat with us"

# The word before the token in the authorization header of a visitor.
TOKEN_PREFIX = "JWT"
# The claim of a conversation token that names the visitor's conversation.
CONVERSATION_CLAIM = "conversation"
START_KEY_REGEX = re.compile(r"^[0-9a-f-]{32,128}$")
START_KEY_PATTERN = START_KEY_REGEX.pattern
COLOR_REGEX = re.compile(r"^#[0-9a-fA-F]{6}$")
COLOR_PATTERN = COLOR_REGEX.pattern

# Seconds a browser or proxy may keep the widget script.
WIDGET_SCRIPT_MAX_AGE = 300
DEFAULT_WIDGET_COLOR = "#202128"
DEFAULT_WIDGET_TEXT_COLOR = "#ffffff"
# The chat page tells the widget to close by posting this message.
WIDGET_CLOSE_MESSAGE = "baserow-agent-chat:close"

BACKGROUND_GRADIENT = "gradient"
BACKGROUND_PLAIN = "plain"
BUTTON_POSITION_RIGHT = "bottom_right"
BUTTON_POSITION_LEFT = "bottom_left"

PUBLIC_CHAT_PATH = "public/agent-chat"

# Who takes part: the capabilities participation rules decide.
CAPABILITY_CHAT = "chat"
CAPABILITY_APPROVE = "approve"
CAPABILITY_CONTINUE = "continue"
CAPABILITIES = (CAPABILITY_CHAT, CAPABILITY_APPROVE, CAPABILITY_CONTINUE)

# Without role based access control the only roles an agent can tell apart are
# the workspace's: every member (EDITOR), only admins (ADMIN), named people
# (CUSTOM) and nobody.
ROLE_EDITOR = "EDITOR"
ROLE_ADMIN = "ADMIN"
ROLE_CUSTOM = "CUSTOM"
ROLE_NOBODY = "NOBODY"
ROLES = (ROLE_EDITOR, ROLE_ADMIN, ROLE_CUSTOM, ROLE_NOBODY)

DEFAULT_ROLES = {
    CAPABILITY_CHAT: ROLE_EDITOR,
    CAPABILITY_APPROVE: ROLE_EDITOR,
    CAPABILITY_CONTINUE: ROLE_NOBODY,
}
