from django.dispatch import Signal

row_comment_created = Signal()
"""Sent with `row_comment`, `row`, `user` and `mentions` (the mentioned users)."""

row_comment_updated = Signal()
"""
Sent with `row_comment`, `row`, `user` and `mentions`, which only holds the users
that were mentioned by this update and not before.
"""

row_comment_deleted = Signal()
"""Sent with `row_comment`, `user` and `mentions`."""

row_comment_restored = Signal()
"""Sent with `row_comment` and `user`, the user who trashed the comment."""

row_comments_notification_mode_updated = Signal()
"""Sent with `user`, `table`, `row_id`, `mode` and `include_user_in_signal`."""
