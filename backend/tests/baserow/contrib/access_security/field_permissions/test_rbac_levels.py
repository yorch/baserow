import pytest

from baserow.contrib.access_security.field_permissions.handler import (
    FieldPermissionsHandler,
)
from baserow.contrib.access_security.field_permissions.role_resolution import (
    get_role_levels,
)
from baserow.contrib.database.fields.operations import WriteFieldValuesOperationType
from baserow.contrib.rbac.teams import SubjectReference, TeamHandler
from baserow.core.handler import CoreHandler
from baserow.core.registries import permission_manager_type_registry
from tests.baserow.contrib.rbac.helpers import assign, set_workspace_role

WRITE = WriteFieldValuesOperationType.type


@pytest.fixture
def setup(data_fixture):
    admin = data_fixture.create_user()
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=admin, members=[user])
    database = data_fixture.create_database_application(workspace=workspace)
    table = data_fixture.create_database_table(database=database)
    other_table = data_fixture.create_database_table(database=database)
    return {
        "admin": admin,
        "user": user,
        "workspace": workspace,
        "table": table,
        "other_table": other_table,
        "field": data_fixture.create_text_field(table=table),
        "other_field": data_fixture.create_text_field(table=other_table),
    }


def can_write(user, field):
    return bool(
        CoreHandler().check_permissions(
            user,
            WRITE,
            workspace=field.table.database.workspace,
            context=field,
            raise_permission_exceptions=False,
        )
    )


def restrict(setup, role="BUILDER"):
    for key in ("field", "other_field"):
        FieldPermissionsHandler.update_field_permissions(
            setup["admin"], setup[key], role
        )


@pytest.mark.django_db
def test_a_role_on_the_table_gives_the_levels_of_that_table(setup):
    restrict(setup)
    set_workspace_role(setup["workspace"], setup["user"], "VIEWER")
    assert not can_write(setup["user"], setup["field"])

    assign(setup["workspace"], setup["user"], "BUILDER", setup["table"])

    assert can_write(setup["user"], setup["field"])
    # The other table still follows the workspace role.
    assert not can_write(setup["user"], setup["other_field"])


@pytest.mark.django_db
def test_a_lower_role_on_the_table_takes_the_levels_away(setup):
    restrict(setup)
    set_workspace_role(setup["workspace"], setup["user"], "BUILDER")
    assert can_write(setup["user"], setup["field"])

    assign(setup["workspace"], setup["user"], "VIEWER", setup["table"])

    assert not can_write(setup["user"], setup["field"])
    assert can_write(setup["user"], setup["other_field"])


@pytest.mark.django_db
def test_team_roles_count_when_the_member_has_no_role_of_their_own(setup):
    restrict(setup)
    set_workspace_role(setup["workspace"], setup["user"], "NO_ROLE_LOW_PRIORITY")
    assert not can_write(setup["user"], setup["field"])

    team = TeamHandler().create_team(
        setup["admin"],
        setup["workspace"],
        "Builders",
        default_role_uid="BUILDER",
        subjects=[SubjectReference("auth.User", setup["user"].id)],
    )
    assert team.id
    from baserow.contrib.rbac.resolution import clear_resolution_cache

    clear_resolution_cache()
    assert can_write(setup["user"], setup["field"])

    assign(setup["workspace"], team, "EDITOR", setup["table"])
    clear_resolution_cache()
    # The team is only an editor on this table, so a builder field is out of reach.
    assert not can_write(setup["user"], setup["field"])
    assert can_write(setup["user"], setup["other_field"])


@pytest.mark.django_db
def test_levels_are_looked_up_on_the_table_of_the_context(setup):
    set_workspace_role(setup["workspace"], setup["user"], "VIEWER")
    assign(setup["workspace"], setup["user"], "EDITOR", setup["table"])
    user = setup["user"]
    workspace = setup["workspace"]

    assert get_role_levels([user], workspace, context=setup["field"])[user.id] == {
        "EDITOR"
    }
    assert (
        get_role_levels([user], workspace, context=setup["other_field"])[user.id]
        == set()
    )


@pytest.mark.django_db
def test_the_permissions_object_uses_the_roles_of_each_table(setup):
    restrict(setup)
    set_workspace_role(setup["workspace"], setup["user"], "VIEWER")
    assign(setup["workspace"], setup["user"], "BUILDER", setup["table"])
    manager = permission_manager_type_registry.get("write_field_values")

    permissions = manager.get_permissions_object(setup["user"], setup["workspace"])

    assert permissions[WRITE]["exceptions"] == [setup["other_field"].id]
