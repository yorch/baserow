import dataclasses
from typing import Any, Dict, Optional

from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext_lazy as _

from baserow.contrib.database.action.scopes import (
    TABLE_ACTION_CONTEXT,
    TableActionScopeType,
)
from baserow.core.action.registries import (
    ActionScopeStr,
    ActionType,
    ActionTypeDescription,
)

from .handler import RowCommentHandler
from .models import RowComment


@dataclasses.dataclass
class RowCommentActionParams:
    comment_id: int
    message: Dict[str, Any]
    row_id: int
    table_id: int
    table_name: str
    database_id: int
    database_name: str
    workspace_id: int
    workspace_name: str


def _base_params(comment: RowComment) -> Dict[str, Any]:
    table = comment.table
    database = table.database
    workspace = database.workspace
    return dict(
        comment_id=comment.id,
        message=comment.message,
        row_id=comment.row_id,
        table_id=table.id,
        table_name=table.name,
        database_id=database.id,
        database_name=database.name,
        workspace_id=workspace.id,
        workspace_name=workspace.name,
    )


class CreateRowCommentActionType(ActionType):
    type = "create_row_comment"
    description = ActionTypeDescription(
        _("Create row comment"),
        _("Comment (%(comment_id)s) has been added to row (%(row_id)s)"),
        TABLE_ACTION_CONTEXT,
    )

    Params = RowCommentActionParams

    @classmethod
    def do(
        cls,
        user: AbstractUser,
        table_id: int,
        row_id: int,
        message: Dict[str, Any],
        view_id: Optional[int] = None,
    ) -> RowComment:
        comment = RowCommentHandler.create_comment(
            user, table_id, row_id, message, view_id=view_id
        )
        params = cls.Params(**_base_params(comment))
        cls.register_action(
            user,
            params,
            cls.scope(table_id),
            workspace=comment.table.database.workspace,
        )
        return comment

    @classmethod
    def scope(cls, table_id: int) -> ActionScopeStr:
        return TableActionScopeType.value(table_id)


class UpdateRowCommentActionType(ActionType):
    type = "update_row_comment"
    description = ActionTypeDescription(
        _("Update row comment"),
        _("Comment (%(comment_id)s) has been updated in row (%(row_id)s)"),
        TABLE_ACTION_CONTEXT,
    )

    @dataclasses.dataclass
    class Params(RowCommentActionParams):
        original_message: Dict[str, Any]

    @classmethod
    def do(
        cls,
        user: AbstractUser,
        table_id: int,
        row_comment_id: int,
        comment_content: Dict[str, Any],
        view_id: Optional[int] = None,
    ) -> RowComment:
        original_message = (
            RowComment.objects.filter(id=row_comment_id, table_id=table_id)
            .values_list("message", flat=True)
            .first()
        )
        comment = RowCommentHandler.update_comment(
            user, table_id, row_comment_id, comment_content, view_id=view_id
        )
        params = cls.Params(
            **_base_params(comment), original_message=original_message or {}
        )
        cls.register_action(
            user,
            params,
            cls.scope(table_id),
            workspace=comment.table.database.workspace,
        )
        return comment

    @classmethod
    def scope(cls, table_id: int) -> ActionScopeStr:
        return TableActionScopeType.value(table_id)


class DeleteRowCommentActionType(ActionType):
    type = "delete_row_comment"
    description = ActionTypeDescription(
        _("Delete row comment"),
        _("Comment (%(comment_id)s) has been deleted from row (%(row_id)s)"),
        TABLE_ACTION_CONTEXT,
    )

    Params = RowCommentActionParams

    @classmethod
    def do(
        cls,
        user: AbstractUser,
        table_id: int,
        row_comment_id: int,
        view_id: Optional[int] = None,
    ) -> RowComment:
        comment = RowCommentHandler.delete_comment(
            user, table_id, row_comment_id, view_id=view_id
        )
        params = cls.Params(**_base_params(comment))
        cls.register_action(
            user,
            params,
            cls.scope(table_id),
            workspace=comment.table.database.workspace,
        )
        return comment

    @classmethod
    def scope(cls, table_id: int) -> ActionScopeStr:
        return TableActionScopeType.value(table_id)
