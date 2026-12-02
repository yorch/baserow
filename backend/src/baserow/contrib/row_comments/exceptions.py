class RowCommentDoesNotExist(Exception):
    """Raised when the requested row comment does not exist."""


class UserNotRowCommentAuthorException(Exception):
    """Raised when a user other than the author edits or deletes a comment."""


class InvalidRowCommentException(Exception):
    """Raised when the message of a comment is not a valid ProseMirror document."""


class InvalidRowCommentMentionException(Exception):
    """Raised when a comment mentions users in a malformed way."""


class InvalidRowCommentsNotificationModeException(ValueError):
    """Raised when an unknown notification mode is given."""
