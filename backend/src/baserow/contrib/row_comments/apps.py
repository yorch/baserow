from django.apps import AppConfig


class RowCommentsConfig(AppConfig):
    name = "baserow.contrib.row_comments"
    label = "row_comments"

    def ready(self):
        from baserow.contrib.database.rows.registries import row_metadata_registry
        from baserow.core.action.registries import action_type_registry
        from baserow.core.mcp.registries import mcp_tool_registry
        from baserow.core.notifications.registries import notification_type_registry
        from baserow.core.registries import operation_type_registry, plugin_registry
        from baserow.core.trash.registries import trash_item_type_registry

        from . import receivers  # noqa: F401
        from .actions import (
            CreateRowCommentActionType,
            DeleteRowCommentActionType,
            UpdateRowCommentActionType,
        )
        from .mcp import (
            CreateRowCommentsMcpTool,
            DeleteRowCommentMcpTool,
            ListRowCommentsMcpTool,
            SearchRowCommentsMcpTool,
            UpdateRowCommentMcpTool,
        )
        from .notification_types import (
            RowCommentMentionNotificationType,
            RowCommentNotificationType,
        )
        from .operations import (
            CreateRowCommentOperationType,
            DeleteRowCommentOperationType,
            ReadRowCommentsOperationType,
            RestoreRowCommentOperationType,
            UpdateRowCommentOperationType,
        )
        from .plugins import RowCommentsPlugin
        from .row_metadata_types import (
            RowCommentCountMetadataType,
            RowCommentsNotificationModeMetadataType,
        )
        from .trash_types import RowCommentTrashableItemType

        plugin_registry.register(RowCommentsPlugin())

        for operation_type in (
            ReadRowCommentsOperationType,
            CreateRowCommentOperationType,
            UpdateRowCommentOperationType,
            DeleteRowCommentOperationType,
            RestoreRowCommentOperationType,
        ):
            operation_type_registry.register(operation_type())

        action_type_registry.register(CreateRowCommentActionType())
        action_type_registry.register(UpdateRowCommentActionType())
        action_type_registry.register(DeleteRowCommentActionType())

        trash_item_type_registry.register(RowCommentTrashableItemType())

        notification_type_registry.register(RowCommentMentionNotificationType())
        notification_type_registry.register(RowCommentNotificationType())

        row_metadata_registry.register(RowCommentCountMetadataType())
        row_metadata_registry.register(RowCommentsNotificationModeMetadataType())

        mcp_tool_registry.register(ListRowCommentsMcpTool())
        mcp_tool_registry.register(SearchRowCommentsMcpTool())
        mcp_tool_registry.register(CreateRowCommentsMcpTool())
        mcp_tool_registry.register(UpdateRowCommentMcpTool())
        mcp_tool_registry.register(DeleteRowCommentMcpTool())
