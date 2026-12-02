class PublicChatUnauthorized(Exception):
    """The visitor has no valid token for what they ask."""


class PublicChatWrongPassword(Exception):
    """The visitor entered a password that doesn't open the chat."""
