from baserow.contrib.database.table.operations import DatabaseTableOperationType


class ReadRowCommentsOperationType(DatabaseTableOperationType):
    type = "database.table.list_comments"


class CreateRowCommentOperationType(DatabaseTableOperationType):
    type = "database.table.create_comment"


class UpdateRowCommentOperationType(DatabaseTableOperationType):
    type = "database.table.update_comment"


class DeleteRowCommentOperationType(DatabaseTableOperationType):
    type = "database.table.delete_comment"


class RestoreRowCommentOperationType(DatabaseTableOperationType):
    type = "database.table.restore_comment"
