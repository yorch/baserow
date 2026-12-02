from typing import Dict, Optional

from django.conf import settings
from django.db.models import Q

from baserow.contrib.database.table.models import Table
from baserow.contrib.database.views.operations import (
    CanReceiveNotificationOnSubmitFormViewOperationType,
    CreateAndUsePersonalViewOperationType,
    CreateViewDecorationOperationType,
    CreateViewFilterGroupOperationType,
    CreateViewFilterOperationType,
    CreateViewGroupByOperationType,
    CreateViewRowCommentOperationType,
    CreateViewRowOperationType,
    CreateViewSortOperationType,
    DeleteViewDecorationOperationType,
    DeleteViewFilterGroupOperationType,
    DeleteViewFilterOperationType,
    DeleteViewGroupByOperationType,
    DeleteViewOperationType,
    DeleteViewRowCommentOperationType,
    DeleteViewRowOperationType,
    DeleteViewSortOperationType,
    DuplicateViewOperationType,
    ListAggregationsViewOperationType,
    ListViewDecorationOperationType,
    ListViewFieldsOperationType,
    ListViewFilterOperationType,
    ListViewGroupByOperationType,
    ListViewRowsOperationType,
    ListViewsOperationType,
    ListViewSortOperationType,
    MoveViewRowOperationType,
    PrioritizeViewGroupByOperationType,
    PrioritizeViewSortOperationType,
    ReadAdjacentViewRowOperationType,
    ReadAggregationsViewOperationType,
    ReadViewDecorationOperationType,
    ReadViewDefaultValuesOperationType,
    ReadViewFieldOptionsOperationType,
    ReadViewFilterGroupOperationType,
    ReadViewFilterOperationType,
    ReadViewGroupByOperationType,
    ReadViewOperationType,
    ReadViewRowCommentsOperationType,
    ReadViewRowOperationType,
    ReadViewSortOperationType,
    RestoreViewOperationType,
    RestoreViewRowCommentOperationType,
    RestoreViewRowOperationType,
    UpdateViewDecorationOperationType,
    UpdateViewDefaultValuesOperationType,
    UpdateViewFieldOptionsOperationType,
    UpdateViewFilterGroupOperationType,
    UpdateViewFilterOperationType,
    UpdateViewGroupByOperationType,
    UpdateViewOperationType,
    UpdateViewPublicOperationType,
    UpdateViewRowCommentOperationType,
    UpdateViewRowOperationType,
    UpdateViewSlugOperationType,
    UpdateViewSortOperationType,
)
from baserow.core.exceptions import PermissionDenied
from baserow.core.handler import CoreHandler
from baserow.core.registries import (
    PermissionManagerType,
    WorkspaceFilterDecision,
    object_scope_type_registry,
)
from baserow.core.types import PermissionCheck
from baserow.core.user.identity import is_human, load_user_types

from .models import OWNERSHIP_TYPE_PERSONAL


def get_personal_view_lowest_role_allowed() -> str:
    """
    Returns the uid of the lowest workspace role that may create and use personal
    views, as configured with the `BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED`
    setting.

    This is the extension point for a role based permission system: the manager that
    owns the roles must grant `CreateAndUsePersonalViewOperationType` to that role and
    to all the roles above it. Without such a manager every workspace member that can
    access the table may create and use personal views.
    """

    return settings.BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED


class ViewOwnershipPermissionManagerType(PermissionManagerType):
    """
    Guards the personal views. Only the owner of a personal view can do something with
    it, and only as long as they are still allowed to create personal views in the
    table. The latter check is delegated to the other permission managers using the
    `CreateAndUsePersonalViewOperationType` operation on the table, which is how a
    role based manager can decide who is allowed to have personal views.

    This manager must come before the managers that grant permissions based on the
    role, so that the denial of someone else's personal view is final.
    """

    type = "view_ownership"

    # The operations an owner can do on their own personal view, as long as they are
    # allowed to use personal views at all. These are also allowed for the roles that
    # normally can't edit the view, like a viewer.
    OPERATIONS_ALLOWED_ON_OWN_VIEW = [
        CreateViewSortOperationType.type,
        ListViewSortOperationType.type,
        ReadViewSortOperationType.type,
        UpdateViewSortOperationType.type,
        DeleteViewSortOperationType.type,
        UpdateViewFieldOptionsOperationType.type,
        ReadViewDefaultValuesOperationType.type,
        UpdateViewDefaultValuesOperationType.type,
        ReadViewOperationType.type,
        UpdateViewOperationType.type,
        DeleteViewOperationType.type,
        CanReceiveNotificationOnSubmitFormViewOperationType.type,
        DuplicateViewOperationType.type,
        CreateViewFilterOperationType.type,
        ListViewFilterOperationType.type,
        ReadViewFilterOperationType.type,
        UpdateViewFilterOperationType.type,
        DeleteViewFilterOperationType.type,
        CreateViewGroupByOperationType.type,
        ListViewGroupByOperationType.type,
        ReadViewGroupByOperationType.type,
        UpdateViewGroupByOperationType.type,
        DeleteViewGroupByOperationType.type,
        PrioritizeViewSortOperationType.type,
        PrioritizeViewGroupByOperationType.type,
        RestoreViewOperationType.type,
        ListAggregationsViewOperationType.type,
        ReadAggregationsViewOperationType.type,
        ReadViewFieldOptionsOperationType.type,
        CreateViewFilterGroupOperationType.type,
        ReadViewFilterGroupOperationType.type,
        UpdateViewFilterGroupOperationType.type,
        DeleteViewFilterGroupOperationType.type,
        CreateViewDecorationOperationType.type,
        UpdateViewDecorationOperationType.type,
        DeleteViewDecorationOperationType.type,
        ReadViewRowOperationType.type,
        ReadAdjacentViewRowOperationType.type,
        ListViewRowsOperationType.type,
        ReadViewRowCommentsOperationType.type,
        CreateViewRowCommentOperationType.type,
        UpdateViewRowCommentOperationType.type,
        DeleteViewRowCommentOperationType.type,
        RestoreViewRowCommentOperationType.type,
        CreateViewRowOperationType.type,
        UpdateViewRowOperationType.type,
        MoveViewRowOperationType.type,
        DeleteViewRowOperationType.type,
        RestoreViewRowOperationType.type,
        ListViewFieldsOperationType.type,
    ]

    # The operations that only the owner can do on a personal view, but for which
    # they still need the permission that the other managers give them. Sharing a
    # view with the public for example requires more than just owning it.
    OPERATIONS_ALLOWED_ON_OWN_VIEW_WITH_UNDERLYING_PERMISSION = [
        UpdateViewSlugOperationType.type,
        UpdateViewPublicOperationType.type,
        ListViewDecorationOperationType.type,
        CreateViewDecorationOperationType.type,
        ReadViewDecorationOperationType.type,
        UpdateViewDecorationOperationType.type,
        DeleteViewDecorationOperationType.type,
    ]

    @property
    def handled_operations(self) -> set:
        return set(self.OPERATIONS_ALLOWED_ON_OWN_VIEW) | set(
            self.OPERATIONS_ALLOWED_ON_OWN_VIEW_WITH_UNDERLYING_PERMISSION
        )

    def actor_is_supported(self, actor) -> bool:
        # Not only users must be handled, the actors that can't have personal views,
        # like tokens, must be denied access to them as well.
        return True

    def get_permissions_object(self, actor, workspace=None):
        # Returning something that isn't `None` makes the frontend permission manager
        # of the same name run for this actor.
        return {}

    @staticmethod
    def _get_view(context):
        """Returns the view the context is, or belongs to, if any."""

        try:
            return object_scope_type_registry.get_parent(
                context,
                at_scope_type=object_scope_type_registry.get("database_view"),
            )
        except Exception:
            # A context that isn't registered as an object scope can't be a view.
            return None

    def check_multiple_permissions(self, checks, workspace=None, include_trash=False):
        if workspace is None:
            return {}

        handled_operations = self.handled_operations
        relevant_checks = [
            check
            for check in checks
            if check.context is not None and check.operation_name in handled_operations
        ]
        load_user_types(check.actor for check in relevant_checks)

        result: Dict[PermissionCheck, object] = {}
        checks_to_verify: Dict[PermissionCheck, PermissionCheck] = {}

        for check in relevant_checks:
            view = self._get_view(check.context)
            if view is None or view.ownership_type != OWNERSHIP_TYPE_PERSONAL:
                continue

            if not is_human(check.actor):
                result[check] = PermissionDenied("Only users can access personal views")
                continue

            if view.owned_by_id != check.actor.id:
                result[check] = PermissionDenied(
                    "The user doesn't own this personal view"
                )
                continue

            if check.operation_name in self.OPERATIONS_ALLOWED_ON_OWN_VIEW:
                checks_to_verify[check] = PermissionCheck(
                    check.actor,
                    CreateAndUsePersonalViewOperationType.type,
                    view.table,
                )
            # The other operations are decided by the next permission managers.

        if checks_to_verify:
            verdicts = CoreHandler().check_multiple_permissions(
                list(set(checks_to_verify.values())),
                workspace=workspace,
                include_trash=include_trash,
                return_permissions_exceptions=True,
            )
            for check, table_check in checks_to_verify.items():
                verdict = verdicts[table_check]
                result[check] = (
                    True if verdict is True else verdict or PermissionDenied()
                )

        return result

    def filter_queryset(self, actor, operation_name, queryset, workspace=None):
        if workspace is None:
            return queryset

        decisions = self.filter_queryset_for_workspaces(
            actor, operation_name, queryset, [workspace]
        )
        if not decisions:
            return queryset

        decision = decisions[workspace.id]
        if decision.q is None:
            return queryset
        return queryset.filter(decision.q)

    def filter_queryset_for_workspaces(
        self, actor, operation_name, queryset, workspaces
    ) -> Optional[Dict[int, WorkspaceFilterDecision]]:
        if operation_name != ListViewsOperationType.type or not workspaces:
            return None

        not_personal = ~Q(ownership_type=OWNERSHIP_TYPE_PERSONAL)
        load_user_types([actor])

        if not is_human(actor):
            decision = WorkspaceFilterDecision(q=not_personal)
        else:
            # Resolved once for all the workspaces. The personal views are only
            # visible in the tables where the user may still use them.
            allowed_tables = CoreHandler().filter_queryset_for_workspaces(
                actor,
                CreateAndUsePersonalViewOperationType.type,
                Table.objects.filter(database__workspace__in=workspaces),
                workspaces,
            )
            decision = WorkspaceFilterDecision(
                q=not_personal
                | Q(
                    ownership_type=OWNERSHIP_TYPE_PERSONAL,
                    owned_by_id=actor.id,
                    table_id__in=allowed_tables.values("id"),
                )
            )

        return {workspace.id: decision for workspace in workspaces}
