import pytest
from rest_framework.status import HTTP_200_OK, HTTP_404_NOT_FOUND

from baserow.contrib.database.table.operations import ListRowsDatabaseTableOperationType
from baserow.contrib.rbac.api.serializers import RoleField
from baserow.contrib.rbac.exceptions import RoleNotExist
from baserow.contrib.rbac.handler import NewRoleAssignment, RoleAssignmentHandler
from baserow.contrib.rbac.models import Role, RoleAssignment
from baserow.contrib.rbac.roles import clear_role_cache, role_cache
from baserow.core.registries import permission_manager_type_registry
from baserow.core.types import PermissionCheck

from .helpers import assign, auth, role_url, setup


class UnknownObject:
    """Something that is no scope type, like a row or a file."""

    def __init__(self, parent=None):
        self.parent = parent
        self.id = 1

    def get_parent(self):
        return self.parent


class Orphan:
    id = 1


def decisions(user, workspace, *contexts):
    manager = permission_manager_type_registry.get("role")
    operation = ListRowsDatabaseTableOperationType.type
    checks = [PermissionCheck(user, operation, context) for context in contexts]
    result = manager.check_multiple_permissions(checks, workspace)
    return [result[check] is True for check in checks]


@pytest.fixture
def other_workspace_role(data_fixture):
    """A role that only exists in a workspace of somebody else."""

    foreign = data_fixture.create_workspace()
    role = Role.objects.create(uid="FOREIGN_ROLE", name="foreign", workspace=foreign)
    clear_role_cache()
    yield role
    clear_role_cache()


@pytest.mark.django_db
def test_an_unknown_object_is_judged_by_its_nearest_known_parent(data_fixture):
    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    unknown = UnknownObject(parent=table)

    # The editor may list the rows of the table, so also of what lives in it.
    assert decisions(s["editor"], ws, unknown) == [True]
    assert decisions(s["nobody"], ws, unknown) == [False]

    # A role on another table doesn't leak to the object.
    other_table = data_fixture.create_database_table(database=s["database"])
    assign(ws, s["nobody"], "EDITOR", other_table)
    assert decisions(s["nobody"], ws, unknown) == [False]
    assign(ws, s["nobody"], "EDITOR", table)
    assert decisions(s["nobody"], ws, unknown) == [True]


@pytest.mark.django_db
def test_an_object_without_any_known_parent_is_denied_even_for_admins(data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]

    assert decisions(s["admin"], ws, Orphan(), UnknownObject()) == [False, False]
    # Known objects keep working for the same admin.
    assert decisions(s["admin"], ws, s["table"]) == [True]


@pytest.mark.django_db
def test_the_role_field_refuses_the_role_of_another_workspace(
    data_fixture, other_workspace_role
):
    workspace = data_fixture.create_workspace()
    field = RoleField()
    field._context = {"workspace": workspace}

    assert field.to_internal_value("EDITOR").uid == "EDITOR"
    assert field.to_internal_value("MEMBER").uid == "BUILDER"
    for uid in ("FOREIGN_ROLE", "READ_ONLY", "NOPE"):
        with pytest.raises(RoleNotExist):
            field.to_internal_value(uid)


@pytest.mark.django_db
def test_a_role_of_another_workspace_cannot_be_assigned(
    api_client, data_fixture, other_workspace_role
):
    s = setup(data_fixture)
    ws = s["workspace"]
    assert role_cache.by_uid("FOREIGN_ROLE") is not None

    response = api_client.post(
        role_url(ws),
        {
            "subject_id": s["viewer"].id,
            "subject_type": "auth.User",
            "role": "FOREIGN_ROLE",
            "scope_id": s["table"].id,
            "scope_type": "database_table",
        },
        format="json",
        **auth(data_fixture, s["admin"]),
    )

    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_ROLE_DOES_NOT_EXIST"
    assert not RoleAssignment.objects.filter(workspace=ws).exists()

    # The roles of the workspace itself are still fine.
    response = api_client.post(
        role_url(ws),
        {
            "subject_id": s["viewer"].id,
            "subject_type": "auth.User",
            "role": "EDITOR",
            "scope_id": s["table"].id,
            "scope_type": "database_table",
        },
        format="json",
        **auth(data_fixture, s["admin"]),
    )
    assert response.status_code == HTTP_200_OK


@pytest.mark.django_db
def test_the_handler_refuses_the_role_of_another_workspace(
    data_fixture, other_workspace_role
):
    s = setup(data_fixture)
    foreign = role_cache.by_uid("FOREIGN_ROLE")

    with pytest.raises(RoleNotExist):
        RoleAssignmentHandler().assign_role_batch_for_user(
            s["admin"],
            s["workspace"],
            [NewRoleAssignment(s["viewer"], foreign, s["table"])],
        )
