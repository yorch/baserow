from typing import Any, Dict, List

from django.contrib.auth.models import AbstractUser
from django.db.models import Count

from rest_framework import serializers

from baserow.contrib.database.rows.registries import RowMetadataType

from .constants import (
    ALL_ROW_COMMENT_NOTIFICATION_MODES,
    ROW_COMMENT_NOTIFICATION_DEFAULT_MODE,
)
from .models import RowComment, RowCommentsNotificationMode


class RowCommentCountMetadataType(RowMetadataType):
    type = "row_comment_count"

    def generate_metadata_for_rows(
        self, user, table, row_ids: List[int]
    ) -> Dict[int, Any]:
        counts = (
            RowComment.objects.filter(table=table, row_id__in=row_ids)
            .values("row_id")
            .order_by("row_id")
            .annotate(count=Count("id"))
        )
        return {entry["row_id"]: entry["count"] for entry in counts}

    def get_example_serializer_field(self):
        return serializers.IntegerField(
            help_text="The number of comments on the row, only present when the row "
            "has at least one.",
            read_only=True,
        )


class RowCommentsNotificationModeMetadataType(RowMetadataType):
    type = "row_comments_notification_mode"

    def generate_metadata_for_rows(
        self, user, table, row_ids: List[int]
    ) -> Dict[int, Any]:
        if not isinstance(user, AbstractUser) or not user.is_authenticated:
            return {}
        modes = RowCommentsNotificationMode.objects.filter(
            table=table, row_id__in=row_ids, user=user
        ).exclude(mode=ROW_COMMENT_NOTIFICATION_DEFAULT_MODE)
        return {entry.row_id: entry.mode for entry in modes}

    def get_example_serializer_field(self):
        return serializers.ChoiceField(
            choices=ALL_ROW_COMMENT_NOTIFICATION_MODES,
            help_text="How the requesting user is notified about the comments of the "
            "row, only present when it is not the default `mentions`.",
            read_only=True,
        )
