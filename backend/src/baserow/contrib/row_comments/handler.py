from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import Prefetch, QuerySet
from django.utils import timezone

from baserow.contrib.database.rows.exceptions import RowDoesNotExist
from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.database.rows.operations import ReadDatabaseRowOperationType
from baserow.contrib.database.table.handler import TableHandler
from baserow.contrib.database.table.models import Table
from baserow.contrib.database.views.handler import ViewHandler
from baserow.contrib.database.views.registries import view_ownership_type_registry
from baserow.contrib.database.views.utils import check_permissions_with_view_fallback
from baserow.core.exceptions import PermissionDenied
from baserow.core.handler import CoreHandler
from baserow.core.models import Workspace
from baserow.core.prosemirror.utils import (
    extract_mentioned_users_in_workspace,
    is_valid_prosemirror_document,
)
from baserow.core.trash.handler import TrashHandler
from baserow.core.types import PermissionCheck
from baserow.core.user.identity import is_human

from .constants import (
    ALL_ROW_COMMENT_NOTIFICATION_MODES,
    RowCommentsNotificationModes,
)
from .exceptions import (
    InvalidRowCommentException,
    InvalidRowCommentMentionException,
    InvalidRowCommentsNotificationModeException,
    RowCommentDoesNotExist,
    UserNotRowCommentAuthorException,
)
from .models import RowComment, RowCommentsNotificationMode
from .operations import (
    CreateRowCommentOperationType,
    DeleteRowCommentOperationType,
    ReadRowCommentsOperationType,
    UpdateRowCommentOperationType,
)
from .signals import (
    row_comment_created,
    row_comment_deleted,
    row_comment_updated,
    row_comments_notification_mode_updated,
)

User = get_user_model()

# The view-level twins of the table operations. They are defined by the database
# app, so they are referred to by name.
VIEW_LIST_COMMENTS = "database.table.view.list_comments"
VIEW_CREATE_COMMENT = "database.table.view.create_comment"
VIEW_UPDATE_COMMENT = "database.table.view.update_comment"
VIEW_DELETE_COMMENT = "database.table.view.delete_comment"


def row_comment_to_plain_text(message: Optional[Dict[str, Any]]) -> str:
    """
    Converts a comment message to plain text. Every top level block is a line.
    Mentions are rendered as `@name` when they carry a label.

    :param message: The ProseMirror document of the comment.
    :return: The text of the comment.
    """

    def node_text(node: Dict[str, Any]) -> str:
        if node.get("type") == "text":
            return node.get("text", "")
        if node.get("type") == "mention":
            attrs = node.get("attrs") or {}
            return f"@{attrs.get('label') or attrs.get('id', '')}"
        if node.get("type") == "hardBreak":
            return "\n"
        return "".join(node_text(child) for child in node.get("content") or [])

    if not message:
        return ""
    return "\n".join(
        node_text(block) for block in (message.get("content") or []) if block
    )


class RowCommentHandler:
    @classmethod
    def _get_view(cls, view_id: Optional[int]):
        return ViewHandler().get_view(view_id) if view_id else None

    @classmethod
    def _check_permission(
        cls,
        user: AbstractUser,
        table: Table,
        table_operation: str,
        view_operation: str,
        view_id: Optional[int] = None,
        row_id: Optional[int] = None,
    ):
        view = cls._get_view(view_id)
        check_permissions_with_view_fallback(
            table_operation,
            view_operation,
            user,
            table,
            view,
            [row_id] if row_id is not None else None,
        )
        return view

    @classmethod
    def _get_row(cls, user, table, row_id, view=None):
        return RowHandler().get_row(user, table, row_id, view=view)

    @classmethod
    def _queryset(cls) -> QuerySet[RowComment]:
        return RowComment.objects.select_related("user", "user__profile")

    @classmethod
    def get_comments(
        cls,
        user: AbstractUser,
        table_id: int,
        row_id: int,
        include_trash: bool = True,
        view_id: Optional[int] = None,
    ) -> QuerySet[RowComment]:
        """
        Returns the comments of a row, newest first.

        :param include_trash: Whether trashed comments are listed too.
        :param view_id: A view to fall back on for the permission check.
        :raises PermissionDenied: When the user may not read the comments.
        :raises RowDoesNotExist: When the row does not exist, or is not visible in
            the given view.
        """

        table = TableHandler().get_table(table_id)
        view = cls._check_permission(
            user,
            table,
            ReadRowCommentsOperationType.type,
            VIEW_LIST_COMMENTS,
            view_id,
            row_id,
        )
        RowHandler().has_row(user, table, row_id, raise_error=True, view=view)

        manager = RowComment.objects_and_trash if include_trash else RowComment.objects
        return (
            manager.filter(table=table, row_id=row_id)
            .select_related("user", "user__profile")
            .order_by("-created_on", "-id")
        )

    @classmethod
    def get_comment_by_id(
        cls,
        user: AbstractUser,
        table_id: int,
        comment_id: int,
        view_id: Optional[int] = None,
    ) -> RowComment:
        """
        Returns a non trashed comment of the table.

        :raises RowCommentDoesNotExist: When the comment, or its row, does not exist.
        """

        table = TableHandler().get_table(table_id)
        try:
            comment = cls._queryset().get(id=comment_id, table=table)
        except RowComment.DoesNotExist:
            raise RowCommentDoesNotExist()

        view = cls._check_permission(
            user,
            table,
            ReadRowCommentsOperationType.type,
            VIEW_LIST_COMMENTS,
            view_id,
            comment.row_id,
        )
        try:
            RowHandler().has_row(
                user, table, comment.row_id, raise_error=True, view=view
            )
        except RowDoesNotExist:
            raise RowCommentDoesNotExist()
        return comment

    @classmethod
    def _validated_mentions(
        cls, message: Dict[str, Any], workspace: Workspace
    ) -> List[AbstractUser]:
        if not isinstance(message, dict) or not is_valid_prosemirror_document(message):
            raise InvalidRowCommentException()
        try:
            return list(extract_mentioned_users_in_workspace(message, workspace))
        except ValueError:
            raise InvalidRowCommentMentionException()

    @classmethod
    def _store_mentions(
        cls, comment: RowComment, users: Iterable[AbstractUser]
    ) -> List[AbstractUser]:
        """
        Makes the given users the mentions of the comment. Identities can be
        mentioned too, so the through table is used instead of the user manager.

        :return: The users that were not mentioned before.
        """

        through = RowComment.mentions.through
        wanted = {user.id: user for user in users}
        existing = set(
            through.objects.filter(rowcomment_id=comment.id).values_list(
                "user_id", flat=True
            )
        )
        through.objects.filter(rowcomment_id=comment.id).exclude(
            user_id__in=wanted.keys()
        ).delete()
        through.objects.bulk_create(
            [
                through(rowcomment_id=comment.id, user_id=user_id)
                for user_id in wanted.keys() - existing
            ],
            ignore_conflicts=True,
        )
        return [wanted[user_id] for user_id in wanted.keys() - existing]

    @classmethod
    def create_comment(
        cls,
        user: AbstractUser,
        table_id: int,
        row_id: int,
        message: Dict[str, Any],
        view_id: Optional[int] = None,
    ) -> RowComment:
        """
        Posts a comment on a row.

        :raises PermissionDenied: When the user may not comment.
        :raises RowDoesNotExist: When the row does not exist.
        :raises InvalidRowCommentException: When the message is not a valid document.
        :raises InvalidRowCommentMentionException: When a mention is malformed.
        """

        table = TableHandler().get_table(table_id)
        view = cls._check_permission(
            user,
            table,
            CreateRowCommentOperationType.type,
            VIEW_CREATE_COMMENT,
            view_id,
            row_id,
        )
        row = cls._get_row(user, table, row_id, view)
        mentions = cls._validated_mentions(message, table.database.workspace)

        with transaction.atomic():
            comment = RowComment.objects.create(
                table=table, row_id=row_id, user=user, message=message
            )
            cls._store_mentions(comment, mentions)

        row_comment_created.send(
            cls, row_comment=comment, row=row, user=user, mentions=mentions
        )
        return comment

    @classmethod
    def update_comment(
        cls,
        user: AbstractUser,
        table_id: int,
        comment_id: int,
        message: Dict[str, Any],
        view_id: Optional[int] = None,
    ) -> RowComment:
        """
        Replaces the message of a comment. Only its author may do so.

        :raises UserNotRowCommentAuthorException: When the user is not the author.
        """

        table = TableHandler().get_table(table_id)
        try:
            comment = cls._queryset().get(id=comment_id, table=table)
        except RowComment.DoesNotExist:
            raise RowCommentDoesNotExist()

        view = cls._check_permission(
            user,
            table,
            UpdateRowCommentOperationType.type,
            VIEW_UPDATE_COMMENT,
            view_id,
            comment.row_id,
        )
        try:
            row = cls._get_row(user, table, comment.row_id, view)
        except RowDoesNotExist:
            raise RowCommentDoesNotExist()

        if comment.user_id != user.id:
            raise UserNotRowCommentAuthorException()

        mentions = cls._validated_mentions(message, table.database.workspace)
        with transaction.atomic():
            comment.message = message
            comment.updated_on = timezone.now()
            comment.save(update_fields=["message", "updated_on"])
            new_mentions = cls._store_mentions(comment, mentions)

        row_comment_updated.send(
            cls, row_comment=comment, row=row, user=user, mentions=new_mentions
        )
        return comment

    @classmethod
    def delete_comment(
        cls,
        user: AbstractUser,
        table_id: int,
        comment_id: int,
        view_id: Optional[int] = None,
    ) -> RowComment:
        """
        Trashes a comment. Only its author may do so.

        :raises UserNotRowCommentAuthorException: When the user is not the author.
        """

        table = TableHandler().get_table(table_id)
        try:
            comment = cls._queryset().get(id=comment_id, table=table)
        except RowComment.DoesNotExist:
            raise RowCommentDoesNotExist()

        view = cls._check_permission(
            user,
            table,
            DeleteRowCommentOperationType.type,
            VIEW_DELETE_COMMENT,
            view_id,
            comment.row_id,
        )
        try:
            cls._get_row(user, table, comment.row_id, view)
        except RowDoesNotExist:
            raise RowCommentDoesNotExist()

        if comment.user_id != user.id:
            raise UserNotRowCommentAuthorException()

        mentions = list(
            User.objects_and_identities.filter(row_comment_mentions=comment)
        )
        TrashHandler.trash(user, table.database.workspace, table.database, comment)
        row_comment_deleted.send(cls, row_comment=comment, user=user, mentions=mentions)
        return comment

    @classmethod
    def get_users_to_notify_for_comment(
        cls, comment: RowComment, exclude_ids: Iterable[int] = ()
    ) -> List[AbstractUser]:
        """
        The users who subscribed to all the comments of the row of the comment, and
        may still read them. The author and the excluded users are left out.
        """

        table = comment.table
        excluded = set(exclude_ids)
        if comment.user_id:
            excluded.add(comment.user_id)

        subscriber_ids = RowCommentsNotificationMode.objects.filter(
            table=table,
            row_id=comment.row_id,
            mode=RowCommentsNotificationModes.MODE_ALL_COMMENTS.value,
        ).values_list("user_id", flat=True)
        users = list(
            User.objects.filter(id__in=subscriber_ids)
            .exclude(id__in=excluded)
            .select_related("profile")
        )
        if not users:
            return []

        workspace = table.database.workspace
        allowed = CoreHandler().check_permission_for_multiple_actors(
            users, ReadRowCommentsOperationType.type, workspace=workspace, context=table
        )
        allowed_ids = {user.id for user in allowed}
        denied = [user for user in users if user.id not in allowed_ids]
        if denied:
            for ownership_type in view_ownership_type_registry.get_all():
                allowed += ownership_type.get_users_to_notify_for_row_comment(
                    table, comment.row_id, denied
                )
        unique = {user.id: user for user in allowed}
        return list(unique.values())

    @classmethod
    def get_notification_modes(
        cls, user: AbstractUser, table_id: int, row_ids: Iterable[int]
    ) -> Dict[int, str]:
        return dict(
            RowCommentsNotificationMode.objects.filter(
                table_id=table_id, row_id__in=list(row_ids), user=user
            ).values_list("row_id", "mode")
        )

    @classmethod
    def update_row_comments_notification_mode(
        cls,
        user: AbstractUser,
        table_id: int,
        row_id: int,
        mode: str,
        include_user_in_signal: bool = False,
        view_id: Optional[int] = None,
        skip_permission_check: bool = False,
    ) -> RowCommentsNotificationMode:
        """
        Sets how the user is notified about the comments of the row.

        :raises InvalidRowCommentsNotificationModeException: When the mode is unknown.
        """

        if mode not in ALL_ROW_COMMENT_NOTIFICATION_MODES:
            raise InvalidRowCommentsNotificationModeException(
                f"Unknown mode {mode}, choose one of "
                f"{', '.join(ALL_ROW_COMMENT_NOTIFICATION_MODES)}."
            )

        table = TableHandler().get_table(table_id)
        if not skip_permission_check:
            view = cls._check_permission(
                user,
                table,
                ReadRowCommentsOperationType.type,
                VIEW_LIST_COMMENTS,
                view_id,
                row_id,
            )
            RowHandler().has_row(user, table, row_id, raise_error=True, view=view)

        record, _ = RowCommentsNotificationMode.objects.update_or_create(
            table=table, row_id=row_id, user=user, defaults={"mode": mode}
        )
        row_comments_notification_mode_updated.send(
            cls,
            user=user,
            table=table,
            row_id=row_id,
            mode=mode,
            include_user_in_signal=include_user_in_signal,
        )
        return record

    @classmethod
    def subscribe_author_if_needed(cls, comment: RowComment):
        """
        A human who comments on a row for the first time gets all the comments of
        that row, unless they already chose a mode.
        """

        author = comment.user
        if author is None or not is_human(author):
            return
        if RowCommentsNotificationMode.objects.filter(
            table_id=comment.table_id, row_id=comment.row_id, user=author
        ).exists():
            return
        cls.update_row_comments_notification_mode(
            author,
            comment.table_id,
            comment.row_id,
            RowCommentsNotificationModes.MODE_ALL_COMMENTS.value,
            include_user_in_signal=True,
            skip_permission_check=True,
        )

    @classmethod
    def search_comments(
        cls,
        user: AbstractUser,
        workspace: Workspace,
        tables: List[Table],
        mentioned_user_ids: Optional[Iterable[int]] = None,
        author_ids: Optional[Iterable[int]] = None,
        created_after: Optional[datetime] = None,
        created_before: Optional[datetime] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> Tuple[List[RowComment], bool]:
        """
        Searches the comments of the given tables, newest first. All filters must
        match. `created_after` is inclusive, `created_before` exclusive.

        :return: The comments of the page and whether more candidates follow. The
            page can be short because comments on trashed rows are left out.
        :raises PermissionDenied: When the user may not read the comments and the
            rows of one of the tables.
        """

        tables = list(tables)
        checks = []
        for table in tables:
            checks.append(
                PermissionCheck(user, ReadRowCommentsOperationType.type, table)
            )
            checks.append(
                PermissionCheck(user, ReadDatabaseRowOperationType.type, table)
            )
        if checks:
            results = CoreHandler().check_multiple_permissions(
                checks, workspace=workspace
            )
            if not all(result is True for result in results.values()):
                raise PermissionDenied(actor=user)
        else:
            return [], False

        def apply_filters(queryset):
            if author_ids:
                queryset = queryset.filter(user_id__in=list(author_ids))
            if created_after is not None:
                queryset = queryset.filter(created_on__gte=created_after)
            if created_before is not None:
                queryset = queryset.filter(created_on__lt=created_before)
            if mentioned_user_ids:
                through = RowComment.mentions.through
                queryset = queryset.filter(
                    id__in=through.objects.filter(
                        user_id__in=list(mentioned_user_ids)
                    ).values("rowcomment_id")
                )
            return queryset

        ordering = ("-created_on", "-id")
        wanted = offset + limit + 1
        if mentioned_user_ids or len(tables) == 1:
            queryset = apply_filters(
                RowComment.objects.filter(table__in=tables)
            ).order_by(*ordering)
            candidates = list(queryset.values_list("id", flat=True)[offset:wanted])
        else:
            # Each table only needs its own newest comments, so the work does not
            # grow with the number of comments of a table.
            per_table = [
                apply_filters(RowComment.objects.filter(table=table))
                .order_by(*ordering)
                .values("id", "created_on")[:wanted]
                for table in tables
            ]
            union = per_table[0].union(*per_table[1:], all=True)
            candidates = [
                row["id"]
                for row in union.order_by(*ordering)[offset:wanted]  # type: ignore
            ]

        has_more = len(candidates) > limit
        candidate_ids = candidates[:limit]

        comments_by_id = {
            comment.id: comment
            for comment in RowComment.objects.filter(id__in=candidate_ids)
            .select_related("user", "user__profile", "table", "table__database")
            .prefetch_related(
                Prefetch(
                    "mentions",
                    queryset=User.objects_and_identities.select_related("profile"),
                )
            )
        }
        comments = [
            comments_by_id[comment_id]
            for comment_id in candidate_ids
            if comment_id in comments_by_id
        ]

        # Comments on trashed rows are hidden, not deleted.
        row_ids_by_table: Dict[int, set] = {}
        for comment in comments:
            row_ids_by_table.setdefault(comment.table_id, set()).add(comment.row_id)
        visible_rows = {}
        tables_by_id = {table.id: table for table in tables}
        for table_id, row_ids in row_ids_by_table.items():
            model = tables_by_id[table_id].get_model()
            visible_rows[table_id] = set(
                model.objects.filter(id__in=row_ids).values_list("id", flat=True)
            )
        comments = [
            comment
            for comment in comments
            if comment.row_id in visible_rows.get(comment.table_id, set())
        ]
        return comments, has_more
