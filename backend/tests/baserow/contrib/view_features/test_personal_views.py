from django.conf import settings
from django.db import transaction
from django.shortcuts import reverse
from django.test import override_settings

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
)

from baserow.contrib.database.table.operations import (
    CreateRowDatabaseTableOperationType,
)
from baserow.contrib.database.views.exceptions import ViewDoesNotExist
from baserow.contrib.database.views.handler import ViewHandler
from baserow.contrib.database.views.models import View
from baserow.contrib.database.views.operations import (
    CreateAndUsePersonalViewOperationType,
    CreatePublicViewOperationType,
    ListViewsOperationType,
    UpdateViewOperationType,
    UpdateViewPublicOperationType,
)
from baserow.contrib.database.views.registries import (
    view_ownership_type_registry,
    view_type_registry,
)
from baserow.contrib.view_features.models import OWNERSHIP_TYPE_PERSONAL
from baserow.core.exceptions import PermissionDenied
from baserow.core.handler import CoreHandler
from baserow.core.registries import (
    ImportExportConfig,
    PermissionManagerType,
    WorkspaceFilterDecision,
    permission_manager_type_registry,
)
from baserow.core.signals import user_permanently_deleted
from baserow.core.subjects import UserSubjectType
from baserow.core.trash.handler import TrashHandler
from baserow.core.types import PermissionCheck

pytestmark = pytest.mark.view_ownership


class RolePermissionManagerStub(PermissionManagerType):
    """
    Stands in for a role based permission manager: the users listed in
    `demoted_user_ids` are no longer allowed to use personal views and, for the other
    operations, to do anything that isn't in `read_only`.
    """

    type = "test_role_stub"
    supported_actor_types = [UserSubjectType.type]
    denied = {}

    def check_multiple_permissions(self, checks, workspace=None, include_trash=False):
        result = {}
        for check in checks:
            if check.actor.id in self.denied.get(check.operation_name, set()):
                result[check] = PermissionDenied(check.actor)
        return result

    def filter_queryset_for_workspaces(
        self, actor, operation_name, queryset, workspaces
    ):
        if actor.id in self.denied.get(operation_name, set()):
            return {w.id: WorkspaceFilterDecision(deny=True) for w in workspaces}
        return None


@pytest.fixture
def role_stub():
    manager = RolePermissionManagerStub()
    manager.denied = {}
    permission_manager_type_registry.register(manager)
    managers = list(settings.PERMISSION_MANAGERS)
    managers.insert(managers.index("member") + 1, manager.type)
    with override_settings(PERMISSION_MANAGERS=managers):
        yield manager
    permission_manager_type_registry.unregister(manager.type)


def _setup(data_fixture):
    owner = data_fixture.create_user()
    other = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=owner)
    data_fixture.create_user_workspace(workspace=workspace, user=other)
    database = data_fixture.create_database_application(workspace=workspace)
    table = data_fixture.create_database_table(database=database)
    return owner, other, workspace, table


@pytest.mark.django_db
def test_personal_ownership_type_is_registered():
    personal = view_ownership_type_registry.get(OWNERSHIP_TYPE_PERSONAL)
    assert personal.type == "personal"
    assert personal.can_be_used_by_integrations is False
    assert (
        personal.get_operation_to_check_to_create_view()
        is CreateAndUsePersonalViewOperationType
    )


@pytest.mark.django_db
def test_create_personal_view_sets_owner(data_fixture):
    owner, other, workspace, table = _setup(data_fixture)

    view = ViewHandler().create_view(
        owner, table, "grid", name="Mine", ownership_type="personal"
    )

    assert view.ownership_type == "personal"
    assert view.owned_by_id == owner.id


@pytest.mark.django_db
def test_create_personal_view_non_human_denied(data_fixture):
    owner, other, workspace, table = _setup(data_fixture)
    identity = data_fixture.create_identity(workspace=workspace)

    # API requests run in a transaction, so the view that was created before the
    # ownership type refused it is rolled back.
    with pytest.raises(PermissionDenied), transaction.atomic():
        ViewHandler().create_view(
            identity, table, "grid", name="Mine", ownership_type="personal"
        )
    assert not View.objects.filter(table=table).exists()


@pytest.mark.django_db
def test_create_personal_view_denied_when_role_does_not_allow_it(
    data_fixture, role_stub
):
    owner, other, workspace, table = _setup(data_fixture)
    role_stub.denied = {CreateAndUsePersonalViewOperationType.type: {other.id}}

    with pytest.raises(PermissionDenied):
        ViewHandler().create_view(
            other, table, "grid", name="Mine", ownership_type="personal"
        )

    view = ViewHandler().create_view(
        owner, table, "grid", name="Mine", ownership_type="personal"
    )
    assert view.owned_by_id == owner.id


@pytest.mark.django_db
def test_list_views_only_returns_own_personal_views(data_fixture, api_client):
    owner, other, workspace, table = _setup(data_fixture)
    owner_token = data_fixture.generate_token(owner)
    other_token = data_fixture.generate_token(other)
    shared = data_fixture.create_grid_view(table=table, order=1)
    mine = data_fixture.create_grid_view(
        table=table, order=2, ownership_type="personal", owned_by=owner
    )
    theirs = data_fixture.create_grid_view(
        table=table, order=3, ownership_type="personal", owned_by=other
    )

    url = reverse("api:database:views:list", kwargs={"table_id": table.id})
    response = api_client.get(url, HTTP_AUTHORIZATION=f"JWT {owner_token}")
    assert response.status_code == HTTP_200_OK
    assert [v["id"] for v in response.json()] == [shared.id, mine.id]

    response = api_client.get(url, HTTP_AUTHORIZATION=f"JWT {other_token}")
    assert [v["id"] for v in response.json()] == [shared.id, theirs.id]


@pytest.mark.django_db
def test_other_user_cannot_access_personal_view(data_fixture, api_client):
    owner, other, workspace, table = _setup(data_fixture)
    other_token = data_fixture.generate_token(other)
    view = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=owner
    )
    url = reverse("api:database:views:item", kwargs={"view_id": view.id})

    response = api_client.get(url, HTTP_AUTHORIZATION=f"JWT {other_token}")
    assert response.status_code == HTTP_401_UNAUTHORIZED
    assert response.json()["error"] == "PERMISSION_DENIED"

    response = api_client.patch(
        url, {"name": "hack"}, format="json", HTTP_AUTHORIZATION=f"JWT {other_token}"
    )
    assert response.status_code == HTTP_401_UNAUTHORIZED

    response = api_client.delete(url, HTTP_AUTHORIZATION=f"JWT {other_token}")
    assert response.status_code == HTTP_401_UNAUTHORIZED
    view.refresh_from_db()
    assert view.name != "hack"
    assert not view.trashed


@pytest.mark.django_db
def test_owner_can_update_and_delete_personal_view(data_fixture, api_client):
    owner, other, workspace, table = _setup(data_fixture)
    token = data_fixture.generate_token(owner)
    view = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=owner
    )
    url = reverse("api:database:views:item", kwargs={"view_id": view.id})

    response = api_client.patch(
        url, {"name": "renamed"}, format="json", HTTP_AUTHORIZATION=f"JWT {token}"
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["name"] == "renamed"

    response = api_client.delete(url, HTTP_AUTHORIZATION=f"JWT {token}")
    assert response.status_code == 204


@pytest.mark.django_db
def test_switch_ownership_type_back_and_forth(data_fixture, api_client):
    owner, other, workspace, table = _setup(data_fixture)
    token = data_fixture.generate_token(owner)
    view = data_fixture.create_grid_view(table=table)
    url = reverse("api:database:views:item", kwargs={"view_id": view.id})

    response = api_client.patch(
        url,
        {"ownership_type": "personal"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["ownership_type"] == "personal"
    assert response.json()["owned_by_id"] == owner.id

    response = api_client.patch(
        url,
        {"ownership_type": "collaborative"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["ownership_type"] == "collaborative"


@pytest.mark.django_db
def test_unknown_ownership_type_is_rejected(data_fixture, api_client):
    owner, other, workspace, table = _setup(data_fixture)
    token = data_fixture.generate_token(owner)
    response = api_client.post(
        reverse("api:database:views:list", kwargs={"table_id": table.id}),
        {"name": "x", "type": "grid", "ownership_type": "nope"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_change_ownership_type_non_human_denied(data_fixture):
    owner, other, workspace, table = _setup(data_fixture)
    identity = data_fixture.create_identity(workspace=workspace)
    view = data_fixture.create_grid_view(table=table)
    personal = view_ownership_type_registry.get("personal")

    with pytest.raises(PermissionDenied):
        personal.change_ownership_type(identity, view)

    assert personal.change_ownership_type(owner, view).owned_by == owner


@pytest.mark.django_db
def test_should_broadcast_signal_to_owner_only(data_fixture):
    owner, other, workspace, table = _setup(data_fixture)
    personal = view_ownership_type_registry.get("personal")
    view = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=owner
    )
    assert personal.should_broadcast_signal_to(view) == ("users", [owner.id])

    view.owned_by = None
    assert personal.should_broadcast_signal_to(view) == ("", None)


@pytest.mark.django_db
def test_trashed_item_owner(data_fixture):
    owner, other, workspace, table = _setup(data_fixture)
    view = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=owner
    )
    assert (
        view_ownership_type_registry.get("personal").get_trashed_item_owner(view)
        == owner
    )


@pytest.mark.django_db
def test_can_import_view_requires_human_owner(data_fixture):
    owner, other, workspace, table = _setup(data_fixture)
    identity = data_fixture.create_identity(workspace=workspace)
    personal = view_ownership_type_registry.get("personal")
    id_mapping = {"owned_by": {owner.email: owner, identity.email: identity}}

    assert personal.can_import_view({"owned_by": owner.email}, id_mapping)
    assert not personal.can_import_view({"owned_by": identity.email}, id_mapping)
    assert not personal.can_import_view({"owned_by": "unknown@x.nl"}, id_mapping)
    assert not personal.can_import_view({"owned_by": None}, id_mapping)


@pytest.mark.django_db
def test_import_personal_view_needs_an_owner_of_the_workspace(data_fixture):
    owner, other, workspace, table = _setup(data_fixture)
    view = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=owner
    )
    config = ImportExportConfig(include_permission_data=False)
    grid_type = view_type_registry.get("grid")
    serialized = grid_type.export_serialized(view, config, None, None, None)
    assert serialized["owned_by"] == owner.email

    id_mapping = {"database_fields": {}, "database_field_select_options": {}}
    imported = grid_type.import_serialized(
        table, dict(serialized), config, id_mapping, {}, None, None
    )
    assert imported.ownership_type == "personal"
    assert imported.owned_by_id == owner.id

    unknown_owner = {**serialized, "owned_by": "nobody@example.com"}
    assert (
        grid_type.import_serialized(
            table, unknown_owner, config, {"database_fields": {}}, {}, None, None
        )
        is None
    )


@pytest.mark.django_db
def test_orphaned_personal_views_are_deleted_with_their_owner(data_fixture):
    owner, other, workspace, table = _setup(data_fixture)
    personal = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=other
    )
    trashed = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=other, trashed=True
    )
    shared = data_fixture.create_grid_view(table=table, owned_by=other)
    other_id = other.id

    other.delete()
    assert View.objects_and_trash.filter(id=personal.id).exists()
    user_permanently_deleted.send(None, user_id=other_id, workspace_ids=[workspace.id])

    assert not View.objects_and_trash.filter(id__in=[personal.id, trashed.id]).exists()
    assert View.objects.filter(id=shared.id).exists()


@pytest.mark.django_db
def test_before_public_view_accessed_requires_owner_permission(data_fixture, role_stub):
    owner, other, workspace, table = _setup(data_fixture)
    view = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=other, public=True
    )
    personal = view_ownership_type_registry.get("personal")
    personal.before_public_view_accessed(view)

    role_stub.denied = {CreatePublicViewOperationType.type: {other.id}}
    with pytest.raises(ViewDoesNotExist):
        personal.before_public_view_accessed(view)

    role_stub.denied = {}
    view.owned_by = None
    with pytest.raises(ViewDoesNotExist):
        personal.before_public_view_accessed(view)


@pytest.mark.django_db
def test_before_form_view_submitted_requires_owner_permission(data_fixture, role_stub):
    owner, other, workspace, table = _setup(data_fixture)
    form = data_fixture.create_form_view(
        table=table, ownership_type="personal", owned_by=other, public=True
    )
    personal = view_ownership_type_registry.get("personal")
    personal.before_form_view_submitted(form, None)

    role_stub.denied = {CreateRowDatabaseTableOperationType.type: {other.id}}
    with pytest.raises(PermissionDenied):
        personal.before_form_view_submitted(form, None)


@pytest.mark.django_db
def test_order_views_only_within_own_ownership_group(data_fixture, api_client):
    owner, other, workspace, table = _setup(data_fixture)
    token = data_fixture.generate_token(owner)
    mine_1 = data_fixture.create_grid_view(
        table=table, order=1, ownership_type="personal", owned_by=owner
    )
    mine_2 = data_fixture.create_grid_view(
        table=table, order=2, ownership_type="personal", owned_by=owner
    )
    theirs = data_fixture.create_grid_view(
        table=table, order=3, ownership_type="personal", owned_by=other
    )
    url = reverse("api:database:views:order", kwargs={"table_id": table.id})

    response = api_client.post(
        url,
        {"view_ids": [mine_2.id, mine_1.id]},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == 204
    mine_1.refresh_from_db()
    mine_2.refresh_from_db()
    assert mine_2.order < mine_1.order

    response = api_client.post(
        url,
        {"view_ids": [mine_1.id, theirs.id]},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_VIEW_NOT_IN_TABLE"

    assert ViewHandler().get_views_order(owner, table, "personal") == [
        mine_2.id,
        mine_1.id,
    ]
    assert ViewHandler().get_views_order(other, table, "personal") == [theirs.id]


@pytest.mark.django_db
def test_duplicate_personal_view_keeps_ownership(data_fixture):
    owner, other, workspace, table = _setup(data_fixture)
    view = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=owner
    )
    duplicated = ViewHandler().duplicate_view(owner, view)
    assert duplicated.ownership_type == "personal"
    assert duplicated.owned_by_id == owner.id

    with pytest.raises(PermissionDenied):
        ViewHandler().duplicate_view(other, view)


@pytest.mark.django_db
def test_trashed_personal_view_can_only_be_restored_by_owner(data_fixture):
    owner, other, workspace, table = _setup(data_fixture)
    view = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=owner
    )
    ViewHandler().delete_view(owner, view)
    view.refresh_from_db()
    assert view.trashed
    # Only the owner has it in their trash.
    assert (
        view_ownership_type_registry.get(view.ownership_type).get_trashed_item_owner(
            view
        )
        == owner
    )
    with pytest.raises(PermissionDenied):
        TrashHandler.restore_item(other, "view", view.id)
    TrashHandler.restore_item(owner, "view", view.id)
    view.refresh_from_db()
    assert not view.trashed


@pytest.mark.django_db
def test_demoted_user_loses_personal_views(data_fixture, role_stub, api_client):
    owner, other, workspace, table = _setup(data_fixture)
    token = data_fixture.generate_token(other)
    shared = data_fixture.create_grid_view(table=table, order=1)
    mine = data_fixture.create_grid_view(
        table=table, order=2, ownership_type="personal", owned_by=other
    )
    url = reverse("api:database:views:list", kwargs={"table_id": table.id})

    response = api_client.get(url, HTTP_AUTHORIZATION=f"JWT {token}")
    assert [v["id"] for v in response.json()] == [shared.id, mine.id]

    role_stub.denied = {CreateAndUsePersonalViewOperationType.type: {other.id}}
    response = api_client.get(url, HTTP_AUTHORIZATION=f"JWT {token}")
    assert [v["id"] for v in response.json()] == [shared.id]

    with pytest.raises(PermissionDenied):
        CoreHandler().check_permissions(
            other,
            UpdateViewOperationType.type,
            workspace=workspace,
            context=mine,
        )
    assert ViewHandler().get_views_order(other, table, "personal") == []


@pytest.mark.django_db
def test_permission_manager_decisions(data_fixture):
    owner, other, workspace, table = _setup(data_fixture)
    identity = data_fixture.create_identity(workspace=workspace)
    manager = permission_manager_type_registry.get("view_ownership")
    personal = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=owner
    )
    shared = data_fixture.create_grid_view(table=table)

    assert manager.actor_is_supported(identity)
    assert manager.get_permissions_object(owner, workspace) == {}

    def check(actor, operation, context):
        c = PermissionCheck(actor, operation.type, context)
        return manager.check_multiple_permissions([c], workspace).get(c)

    # The owner is allowed, in the lack of a role manager, on own operations.
    assert check(owner, UpdateViewOperationType, personal) is True
    # Somebody else is denied, whatever the operation.
    assert isinstance(check(other, UpdateViewOperationType, personal), PermissionDenied)
    assert isinstance(
        check(other, UpdateViewPublicOperationType, personal), PermissionDenied
    )
    # Non human actors are denied as well.
    assert isinstance(
        check(identity, UpdateViewOperationType, personal), PermissionDenied
    )
    # Operations that need the underlying permission don't get a verdict.
    assert check(owner, UpdateViewPublicOperationType, personal) is None
    # Collaborative views, other contexts and missing context have no verdict.
    assert check(other, UpdateViewOperationType, shared) is None
    assert check(identity, UpdateViewOperationType, shared) is None
    assert check(owner, UpdateViewOperationType, table) is None
    assert check(owner, UpdateViewOperationType, None) is None
    assert check(owner, CreateAndUsePersonalViewOperationType, table) is None
    # Without a workspace nothing is decided.
    c = PermissionCheck(owner, UpdateViewOperationType.type, personal)
    assert manager.check_multiple_permissions([c], None) == {}


@pytest.mark.django_db
def test_permission_manager_filter_queryset_multiple_workspaces(
    data_fixture, role_stub
):
    owner, other, workspace, table = _setup(data_fixture)
    workspace_2 = data_fixture.create_workspace(user=owner)
    data_fixture.create_user_workspace(workspace=workspace_2, user=other)
    table_2 = data_fixture.create_database_table(
        database=data_fixture.create_database_application(workspace=workspace_2)
    )
    identity = data_fixture.create_identity(workspace=workspace)

    shared = data_fixture.create_grid_view(table=table)
    owner_view = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=owner
    )
    other_view = data_fixture.create_grid_view(
        table=table, ownership_type="personal", owned_by=other
    )
    other_view_2 = data_fixture.create_grid_view(
        table=table_2, ownership_type="personal", owned_by=other
    )

    def visible(actor, workspaces):
        qs = CoreHandler().filter_queryset_for_workspaces(
            actor, ListViewsOperationType.type, View.objects.all(), workspaces
        )
        return set(qs.values_list("id", flat=True))

    both = [workspace, workspace_2]
    assert visible(owner, both) == {shared.id, owner_view.id}
    assert visible(other, both) == {shared.id, other_view.id, other_view_2.id}
    assert visible(identity, [workspace]) == {shared.id}

    # Single workspace variant.
    qs = CoreHandler().filter_queryset(
        other, ListViewsOperationType.type, View.objects.filter(table=table), workspace
    )
    assert set(qs.values_list("id", flat=True)) == {shared.id, other_view.id}

    role_stub.denied = {CreateAndUsePersonalViewOperationType.type: {other.id}}
    assert visible(other, both) == {shared.id}
    # No decision for operations that aren't the list of views.
    manager = permission_manager_type_registry.get("view_ownership")
    assert (
        manager.filter_queryset_for_workspaces(
            other, "database.table.read_view_order", View.objects.all(), both
        )
        is None
    )


def test_view_ownership_operations_are_derived_from_the_registry():
    from baserow.contrib.database.views.operations import (
        CreateViewFilterOperationType,
        ListViewDecorationOperationType,
        ReadViewDecorationOperationType,
        UpdateViewSlugOperationType,
    )
    from baserow.contrib.view_features.permission_manager import (
        ViewOwnershipPermissionManagerType as ManagerType,
    )
    from baserow.core.registries import operation_type_registry

    handled = ManagerType().handled_operations
    own_view = ManagerType.get_operations_allowed_on_own_view()
    deferred = ManagerType.get_operations_deferred_to_other_managers()

    assert handled == own_view | deferred
    assert not own_view & deferred
    assert handled == {
        o.type
        for o in operation_type_registry.get_all()
        if o.type.startswith("database.table.view.")
    }
    assert CreateViewFilterOperationType.type in own_view
    assert deferred == {
        UpdateViewSlugOperationType.type,
        UpdateViewPublicOperationType.type,
        ListViewDecorationOperationType.type,
        ReadViewDecorationOperationType.type,
    }
    # The operations on the list of views are handled by the queryset filter.
    assert ListViewsOperationType.type not in handled
