from rest_framework.status import (
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
)

ERROR_AGENT_PUBLIC_CHAT_UNAUTHORIZED = (
    "ERROR_AGENT_PUBLIC_CHAT_UNAUTHORIZED",
    HTTP_401_UNAUTHORIZED,
    "The chat is protected with a password or the conversation isn't yours. "
    "Enter the password again.",
)
ERROR_AGENT_PUBLIC_CHAT_WRONG_PASSWORD = (
    "ERROR_AGENT_PUBLIC_CHAT_WRONG_PASSWORD",
    HTTP_401_UNAUTHORIZED,
    "The password is incorrect.",
)
ERROR_AGENT_RULE_LEAVES_NO_APPROVER = (
    "ERROR_AGENT_RULE_LEAVES_NO_APPROVER",
    HTTP_400_BAD_REQUEST,
    "Nobody could approve tool calls with this rule.",
)
