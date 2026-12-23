from collections import defaultdict
from typing import Dict, List, Optional, Set

from django.contrib.auth.models import AbstractUser

from baserow.contrib.database.views.handler import ViewHandler
from baserow.contrib.database.views.models import View
from baserow.contrib.database.views.operations import (
    CreateViewFilterOperationType,
    ReadViewDefaultValuesOperationType,
    ReadViewRowCommentsOperationType,
    UpdateViewFieldOptionsOperationType,
)
from baserow.contrib.database.views.registries import (
    ViewOwnershipType,
    view_type_registry,
)
from baserow.contrib.database.views.row_checker import (
    FilteredViewRowChecker,
    FilteredViewRows,
)
from baserow.contrib.rbac.constants import RESTRICTED_VIEW_OWNERSHIP_TYPE
from baserow.core.exceptions import PermissionDenied
from baserow.core.handler import CoreHandler
from baserow.core.types import PermissionCheck


class RestrictedViewOwnershipType(ViewOwnershipType):
    """
    A restricted view applies its filters to everybody who cannot edit them, so
    those users only see part of the rows. Hidden fields stay hidden and the view
    configuration they can't change is left out of the serialized view.
    """

    type = RESTRICTED_VIEW_OWNERSHIP_TYPE
    default_values_authorized_when_configured = True

    def is_compatible_with_view_type(self, view_type) -> bool:
        return view_type.type != "form"

    def change_ownership_type(self, user: AbstractUser, view: View) -> View:
        raise PermissionDenied("Restricted views cannot change ownership type.")

    def enforce_apply_filters(self, user: Optional[AbstractUser], view: View) -> bool:
        if user is None:
            return False

        return not CoreHandler().check_permissions(
            user,
            CreateViewFilterOperationType.type,
            workspace=view.table.database.workspace,
            context=view,
            raise_permission_exceptions=False,
        )

    def _get_hidden_field_ids(self, view: View) -> Set[int]:
        view = view.specific
        view_type = view_type_registry.get_by_model(view.specific_class)
        return view_type.get_hidden_fields(view)

    def get_hidden_field_ids_for_user(
        self, user: Optional[AbstractUser], view: View
    ) -> Set[int]:
        if user is None:
            return set()

        if CoreHandler().check_permissions(
            user,
            UpdateViewFieldOptionsOperationType.type,
            workspace=view.table.database.workspace,
            context=view,
            raise_permission_exceptions=False,
        ):
            return set()

        return self._get_hidden_field_ids(view)

    def enhance_list_fields_queryset(self, user, view, queryset):
        hidden_field_ids = self.get_hidden_field_ids_for_user(user, view)
        if not hidden_field_ids:
            return queryset
        return queryset.exclude(id__in=hidden_field_ids)

    def prepare_views_for_user(
        self,
        user: Optional[AbstractUser],
        views: List[View],
        includes: Optional[Set[str]] = None,
    ) -> List[View]:
        if not views or user is None:
            return views

        need_filters = includes is None or "filters" in includes
        need_sortings = includes is None or "sortings" in includes
        need_group_bys = includes is None or "group_bys" in includes
        need_decorations = includes is None or "decorations" in includes
        need_defaults = includes is None or "default_row_values" in includes
        need_field_options = any(
            (need_sortings, need_group_bys, need_decorations, need_defaults)
        )
        if not need_filters and not need_field_options:
            return views

        views_by_workspace = defaultdict(list)
        for view in views:
            views_by_workspace[view.table.database.workspace].append(view)

        can_create_filter: Dict[int, bool] = {}
        can_update_field_options: Dict[int, bool] = {}
        can_read_default_values: Dict[int, bool] = {}
        for workspace, workspace_views in views_by_workspace.items():
            checks = []
            for view in workspace_views:
                if need_filters:
                    checks.append(
                        (
                            "filters",
                            view,
                            PermissionCheck(
                                user, CreateViewFilterOperationType.type, view
                            ),
                        )
                    )
                if need_field_options:
                    checks.append(
                        (
                            "field_options",
                            view,
                            PermissionCheck(
                                user,
                                UpdateViewFieldOptionsOperationType.type,
                                view,
                            ),
                        )
                    )
                if need_defaults:
                    checks.append(
                        (
                            "defaults",
                            view,
                            PermissionCheck(
                                user,
                                ReadViewDefaultValuesOperationType.type,
                                view,
                            ),
                        )
                    )

            results = (
                CoreHandler().check_multiple_permissions(
                    checks=[c for _, _, c in checks], workspace=workspace
                )
                if checks
                else {}
            )
            for kind, view, check in checks:
                allowed = results.get(check) is True
                if kind == "filters":
                    can_create_filter[view.id] = allowed
                elif kind == "field_options":
                    can_update_field_options[view.id] = allowed
                elif kind == "defaults":
                    can_read_default_values[view.id] = allowed

        for view in views:
            prefetched = getattr(view, "_prefetched_objects_cache", None)
            if prefetched is None:
                prefetched = {}
                view._prefetched_objects_cache = prefetched
            hide_filters = need_filters and not can_create_filter.get(view.id, False)
            can_update_options = can_update_field_options.get(view.id, False)
            if hide_filters:
                prefetched["viewfilter_set"] = []
                prefetched["filter_groups"] = []

            hidden_field_ids = set()
            if need_field_options and not can_update_options:
                hidden_field_ids = self._get_hidden_field_ids(view)
                if need_sortings:
                    prefetched["viewsort_set"] = [
                        view_sort
                        for view_sort in view.viewsort_set.all()
                        if view_sort.field_id not in hidden_field_ids
                    ]
                if need_group_bys:
                    prefetched["viewgroupby_set"] = [
                        view_group_by
                        for view_group_by in view.viewgroupby_set.all()
                        if view_group_by.field_id not in hidden_field_ids
                    ]
                if need_decorations:
                    prefetched["viewdecoration_set"] = []
                if need_defaults:
                    if can_read_default_values.get(view.id, False):
                        prefetched["view_default_values"] = [
                            default_value
                            for default_value in view.view_default_values.all()
                            if default_value.field_id not in hidden_field_ids
                        ]
                    else:
                        prefetched["view_default_values"] = []
            elif need_defaults and not can_read_default_values.get(view.id, False):
                prefetched["view_default_values"] = []

        return views

    def can_modify_rows(self, view: View, row_ids: Optional[List[int]] = None) -> bool:
        if not row_ids:
            return True

        # The API views pass the row id from the URL as a string.
        requested_row_ids = {int(row_id) for row_id in row_ids}
        model = view.table.get_model()
        visible_row_ids = set(
            ViewHandler()
            .apply_filters(view, model.objects.filter(id__in=requested_row_ids))
            .values_list("id", flat=True)
        )
        return requested_row_ids.issubset(visible_row_ids)

    def get_users_to_notify_for_row_comment(
        self,
        table,
        row_id: int,
        users: List["AbstractUser"],
    ) -> List["AbstractUser"]:
        if not users:
            return []

        workspace = table.database.workspace
        restricted_views = list(
            table.view_set.filter(
                ownership_type=self.type,
                trashed=False,
            ).select_related("table__database__workspace")
        )
        if not restricted_views:
            return []

        row_checker = FilteredViewRowChecker(
            table.get_model(),
            table.view_set.filter(ownership_type=self.type, trashed=False),
            only_include_views_which_want_realtime_events=False,
        )
        visible_views = []
        for (
            filtered_view_rows
        ) in row_checker.get_filtered_views_where_row_ids_are_visible([row_id]):
            allowed = filtered_view_rows.allowed_row_ids
            if allowed is FilteredViewRows.ALL_ROWS_ALLOWED or row_id in allowed:
                visible_views.append(filtered_view_rows.view)
        if not visible_views:
            return []

        checks = [
            PermissionCheck(user, ReadViewRowCommentsOperationType.type, view)
            for user in users
            for view in visible_views
        ]
        results = CoreHandler().check_multiple_permissions(
            checks=checks, workspace=workspace
        )
        allowed_user_ids = {
            check.original_actor.id
            for check in checks
            if results.get(check) is True and check.original_actor is not None
        }
        return [user for user in users if user.id in allowed_user_ids]
