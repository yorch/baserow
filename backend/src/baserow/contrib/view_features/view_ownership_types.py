from typing import Dict, List, Literal, Optional, Tuple, Type

from django.contrib.auth.models import AbstractUser

from baserow.contrib.database.table.operations import (
    CreateRowDatabaseTableOperationType,
)
from baserow.contrib.database.views.exceptions import ViewDoesNotExist
from baserow.contrib.database.views.models import View
from baserow.contrib.database.views.operations import (
    CreateAndUsePersonalViewOperationType,
    CreatePublicViewOperationType,
)
from baserow.contrib.database.views.registries import ViewOwnershipType
from baserow.core.exceptions import PermissionDenied
from baserow.core.handler import CoreHandler
from baserow.core.registries import OperationType
from baserow.core.user.identity import is_human, load_user_types

from .models import OWNERSHIP_TYPE_PERSONAL


def is_human_user(user) -> bool:
    """Whether the given actor is a real user, so not an identity or a token."""

    load_user_types([user])
    return is_human(user)


class PersonalViewOwnershipType(ViewOwnershipType):
    """
    A personal view is only visible to, and usable by, the user who created it.
    Everybody else never sees it: it's excluded from the lists, the order and the
    real time events.
    """

    type = OWNERSHIP_TYPE_PERSONAL

    # Integrations are shared by everyone working on an application, so they can't
    # use a view that belongs to a single user.
    can_be_used_by_integrations = False

    def get_operation_to_check_to_create_view(self) -> Type[OperationType]:
        return CreateAndUsePersonalViewOperationType

    def view_created(self, user: AbstractUser, view: View, workspace):
        if not is_human_user(user):
            raise PermissionDenied("Only users can create personal views.")

    def change_ownership_type(self, user: AbstractUser, view: View) -> View:
        if not is_human_user(user):
            raise PermissionDenied("Only users can own personal views.")

        view.ownership_type = self.type
        view.owned_by = user
        return view

    def should_broadcast_signal_to(
        self, view: View
    ) -> Tuple[Literal["table", "users", "refresh", ""], Optional[List[int]]]:
        if view.owned_by_id is None:
            return "", None
        return "users", [view.owned_by_id]

    def get_trashed_item_owner(self, view: View):
        return view.owned_by

    def can_import_view(self, serialized_data: Dict, id_mapping: Dict) -> bool:
        owner_email = serialized_data.get("owned_by")
        if not owner_email:
            return False

        owner = id_mapping.get("owned_by", {}).get(owner_email)
        return owner is not None and is_human_user(owner)

    def before_form_view_submitted(self, form, request):
        # A personal form is only available as long as its owner may still add
        # rows to the table, so that demoted users can't keep collecting data.
        owner = form.owned_by
        if owner is None:
            raise PermissionDenied()

        CoreHandler().check_permissions(
            owner,
            CreateRowDatabaseTableOperationType.type,
            workspace=form.table.database.workspace,
            context=form.table,
        )

    def before_public_view_accessed(self, view: View):
        # The public link of a personal view stops working when its owner can't
        # share views publicly anymore.
        owner = view.owned_by
        has_permission = owner is not None and CoreHandler().check_permissions(
            owner,
            CreatePublicViewOperationType.type,
            workspace=view.table.database.workspace,
            context=view.table,
            raise_permission_exceptions=False,
        )
        if not has_permission:
            raise ViewDoesNotExist("The view does not exist.")
