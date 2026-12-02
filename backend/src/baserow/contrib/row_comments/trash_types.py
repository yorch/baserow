from typing import Any, Optional

from django.dispatch import receiver

from baserow.contrib.database.table.models import Table
from baserow.core.exceptions import TrashItemDoesNotExist
from baserow.core.models import TrashEntry
from baserow.core.trash.registries import TrashableItemType
from baserow.core.trash.signals import permanently_deleted

from .models import RowComment
from .operations import RestoreRowCommentOperationType
from .signals import row_comment_restored


class RowCommentTrashableItemType(TrashableItemType):
    type = "row_comment"
    model_class = RowComment

    def get_parent(self, trashed_item: RowComment) -> Optional[Any]:
        try:
            table = Table.objects_and_trash.select_related("database__workspace").get(
                id=trashed_item.table_id
            )
        except Table.DoesNotExist:
            raise TrashItemDoesNotExist()
        model = table.get_model()
        try:
            return model.objects_and_trash.get(id=trashed_item.row_id)
        except model.DoesNotExist:
            raise TrashItemDoesNotExist()

    def get_name(self, trashed_item: RowComment) -> str:
        return " "

    def get_names(self, trashed_item: RowComment) -> list:
        return [" "]

    def restore(self, trashed_item: RowComment, trash_entry: TrashEntry):
        super().restore(trashed_item, trash_entry)
        row_comment_restored.send(
            self, row_comment=trashed_item, user=trash_entry.user_who_trashed
        )

    def permanently_delete_item(self, trashed_item: RowComment, *args, **kwargs):
        trashed_item.delete()

    def get_restore_operation_type(self) -> str:
        return RestoreRowCommentOperationType.type

    def get_restore_operation_context(self, trash_entry, trashed_item) -> Any:
        return trashed_item.table

    def get_owner(self, trashed_item: RowComment):
        return trashed_item.user


@receiver(permanently_deleted, sender="row")
def delete_comments_of_permanently_deleted_row(
    sender, trash_item_id, trash_item, parent_id, **kwargs
):
    RowComment.objects_and_trash.filter(
        table_id=trash_item.baserow_table_id, row_id=trash_item_id
    ).delete()


@receiver(permanently_deleted, sender="rows")
def delete_comments_of_permanently_deleted_rows(
    sender, trash_item_id, trash_item, parent_id, **kwargs
):
    RowComment.objects_and_trash.filter(
        table_id=trash_item.table_id, row_id__in=trash_item.row_ids
    ).delete()
