from django.db.models import Q

from baserow.contrib.database.views.models import View
from baserow.contrib.database.ws.views.rows.registries import ViewRealtimeRowsType
from baserow.contrib.rbac.constants import RESTRICTED_VIEW_OWNERSHIP_TYPE
from baserow.ws.registries import page_registry


class RestrictedViewRealtimeRowsType(ViewRealtimeRowsType):
    type = "restricted_view"

    def get_views_filter(self) -> Q:
        return Q(ownership_type=RESTRICTED_VIEW_OWNERSHIP_TYPE)

    def broadcast(self, view, payload, user=None):
        view_page_type = page_registry.get("restricted_view")
        view_page_type.broadcast(
            payload,
            getattr(user, "web_socket_id", None),
            restricted_view_id=view.id,
            table_id=view.table_id,
        )

    def broadcast_force_rows_refresh(self, view: View) -> None:
        view_page_type = page_registry.get("restricted_view")
        view_page_type.broadcast(
            {"type": "force_view_rows_refresh", "view_id": view.id},
            restricted_view_id=view.id,
            table_id=view.table_id,
        )
