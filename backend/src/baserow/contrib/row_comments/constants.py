from enum import StrEnum


class RowCommentsNotificationModes(StrEnum):
    """
    How a user is notified about the comments posted on a row.
    """

    MODE_ALL_COMMENTS = "all"
    MODE_ONLY_MENTIONS = "mentions"


ALL_ROW_COMMENT_NOTIFICATION_MODES = [
    mode.value for mode in RowCommentsNotificationModes
]
ROW_COMMENT_NOTIFICATION_DEFAULT_MODE = (
    RowCommentsNotificationModes.MODE_ONLY_MENTIONS.value
)
