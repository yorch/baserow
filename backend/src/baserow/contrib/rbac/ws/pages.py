from baserow.contrib.database.views.models import View
from baserow.contrib.rbac.constants import RESTRICTED_VIEW_OWNERSHIP_TYPE
from baserow.contrib.rbac.operations import (
    ListenToAllRestrictedViewEventsOperationType,
)
from baserow.core.exceptions import PermissionException, UserNotInWorkspace
from baserow.core.handler import CoreHandler
from baserow.core.trash.handler import TrashHandler
from baserow.ws.registries import PageType


class RestrictedViewPageType(PageType):
    type = "restricted_view"
    parameters = ["restricted_view_id", "table_id"]

    def can_add(self, user, web_socket_id, restricted_view_id, table_id, **kwargs):
        if not restricted_view_id or not table_id:
            return False

        view = (
            View.objects.select_related("table__database__workspace")
            .filter(
                id=restricted_view_id,
                table_id=table_id,
                ownership_type=RESTRICTED_VIEW_OWNERSHIP_TYPE,
                trashed=False,
            )
            .first()
        )
        if view is None or TrashHandler.item_has_a_trashed_parent(
            view.table, check_item_also=True
        ):
            return False

        try:
            CoreHandler().check_permissions(
                user,
                ListenToAllRestrictedViewEventsOperationType.type,
                workspace=view.table.database.workspace,
                context=view,
            )
        except (PermissionException, UserNotInWorkspace):
            return False

        return True

    def get_group_name(self, restricted_view_id, table_id=None, **kwargs):
        return f"restricted-view-{restricted_view_id}"

    def get_permission_channel_group_name(
        self, restricted_view_id, table_id=None, **kwargs
    ):
        if table_id is None:
            return None
        return f"permissions-table-{table_id}"
