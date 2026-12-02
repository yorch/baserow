from django.contrib.auth import get_user_model
from django.db import models

from baserow.contrib.database.table.models import Table
from baserow.core.mixins import (
    CreatedAndUpdatedOnMixin,
    HierarchicalModelMixin,
    TrashableModelMixin,
)

from .constants import (
    ALL_ROW_COMMENT_NOTIFICATION_MODES,
    ROW_COMMENT_NOTIFICATION_DEFAULT_MODE,
)

User = get_user_model()


class RowComment(
    HierarchicalModelMixin,
    TrashableModelMixin,
    CreatedAndUpdatedOnMixin,
    models.Model,
):
    """
    A comment posted on a row. Rows live in dynamic tables, so the row is only
    referenced by its id.
    """

    table = models.ForeignKey(Table, on_delete=models.CASCADE)
    row_id = models.PositiveIntegerField()
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    message = models.JSONField(default=dict)
    mentions = models.ManyToManyField(User, related_name="row_comment_mentions")

    class Meta:
        ordering = ("-created_on",)
        indexes = [
            models.Index(
                fields=["table", "row_id", "-created_on"],
                name="rowcomment_row_created_idx",
            ),
            models.Index(
                fields=["table", "-created_on"], name="rowcomment_table_created_idx"
            ),
            models.Index(
                fields=["table", "user", "-created_on"],
                name="rowcomment_table_author_idx",
            ),
        ]

    def get_parent(self):
        """The row (an instance of the dynamic table model) the comment is on."""

        model = self.table.get_model()
        return model.objects_and_trash.get(id=self.row_id)


class RowCommentsNotificationMode(CreatedAndUpdatedOnMixin, models.Model):
    """
    How a user wants to be notified about the comments of one row. A missing record
    means the default mode, where only mentions notify.
    """

    table = models.ForeignKey(Table, on_delete=models.CASCADE)
    row_id = models.PositiveIntegerField()
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True)
    mode = models.CharField(
        max_length=32,
        choices=[(mode, mode) for mode in ALL_ROW_COMMENT_NOTIFICATION_MODES],
        default=ROW_COMMENT_NOTIFICATION_DEFAULT_MODE,
    )

    class Meta:
        unique_together = [("table", "row_id", "user")]
