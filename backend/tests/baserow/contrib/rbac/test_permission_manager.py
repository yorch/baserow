import pytest

from baserow.contrib.database.table.models import Table
from baserow.contrib.database.table.operations import (
    CreateRowDatabaseTableOperationType,
    ListRowsDatabaseTableOperationType,
    ReadDatabaseTableOperationType,
    UpdateDatabaseTableOperationType,
)
from baserow.contrib.rbac.models import Team
from baserow.contrib.rbac.operations import (
    CreateTeamOperationType,
    ListTeamsOperationType,
)
from baserow.contrib.rbac.permission_manager import RolePermissionManagerType
from baserow.contrib.rbac.teams import TeamHandler
from baserow.core.handler import CoreHandler
from baserow.core.operations import (
    ListApplicationsWorkspaceOperationType,
    ReadApplicationOperationType,
    UpdateWorkspaceOperationType,
)
from baserow.core.registries import permission_manager_type_registry

from .helpers import assign, can, set_workspace_role, setup


def test_role_manager_is_registered():
    assert isinstance(
        permission_manager_type_registry.get("role"), RolePermissionManagerType
    )


@pytest.mark.django_db
def test_workspace_roles_decide_the_operations(data_fixture):
    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]

    assert can(s["admin"], UpdateWorkspaceOperationType.type, ws)
    assert not can(s["builder"], UpdateWorkspaceOperationType.type, ws)
    assert can(s["builder"], UpdateDatabaseTableOperationType.type, ws, table)
    assert can(s["editor"], CreateRowDatabaseTableOperationType.type, ws, table)
    assert not can(s["editor"], UpdateDatabaseTableOperationType.type, ws, table)
    assert can(s["viewer"], ListRowsDatabaseTableOperationType.type, ws, table)
    assert not can(s["viewer"], CreateRowDatabaseTableOperationType.type, ws, table)
    # Without a role of their own and without teams nothing is allowed.
    assert not can(s["nobody"], ListRowsDatabaseTableOperationType.type, ws, table)


@pytest.mark.django_db
def test_no_access_and_unknown_stored_roles_deny_everything(data_fixture):
    s = setup(data_fixture)
    set_workspace_role(s["workspace"], s["viewer"], "NO_ACCESS")
    assert not can(
        s["viewer"],
        ListRowsDatabaseTableOperationType.type,
        s["workspace"],
        s["table"],
    )


@pytest.mark.django_db
def test_role_on_a_closer_scope_wins_over_the_workspace_role(data_fixture):
    s = setup(data_fixture)
    ws, table, database = s["workspace"], s["table"], s["database"]

    # A viewer of the workspace edits one table.
    assign(ws, s["viewer"], "EDITOR", table)
    assert can(s["viewer"], CreateRowDatabaseTableOperationType.type, ws, table)
    other_table = data_fixture.create_database_table(database=database)
    assert not can(
        s["viewer"], CreateRowDatabaseTableOperationType.type, ws, other_table
    )

    # An editor of the workspace gets less on one table.
    assign(ws, s["editor"], "VIEWER", table)
    assert not can(s["editor"], CreateRowDatabaseTableOperationType.type, ws, table)
    assert can(s["editor"], CreateRowDatabaseTableOperationType.type, ws, other_table)


@pytest.mark.django_db
def test_no_access_on_an_application_hides_it(data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    assign(ws, s["editor"], "NO_ACCESS", s["database"])
    assert not can(
        s["editor"],
        ListRowsDatabaseTableOperationType.type,
        ws,
        s["table"],
    )
    assert not can(s["editor"], ReadApplicationOperationType.type, ws, s["database"])


@pytest.mark.django_db
def test_admin_on_a_scope_stays_admin_inside_it(data_fixture):
    s = setup(data_fixture)
    ws, table, database = s["workspace"], s["table"], s["database"]
    assign(ws, s["viewer"], "ADMIN", database)
    # An own admin role drops the roles on lower scopes.
    assign(ws, s["viewer"], "VIEWER", table)
    assert can(s["viewer"], UpdateDatabaseTableOperationType.type, ws, table)


@pytest.mark.django_db
def test_role_inside_makes_the_ancestors_readable(data_fixture):
    s = setup(data_fixture)
    ws, table, database = s["workspace"], s["table"], s["database"]
    user = s["nobody"]
    assert not can(user, ReadApplicationOperationType.type, ws, database)

    assign(ws, user, "EDITOR", table)
    assert can(user, ReadApplicationOperationType.type, ws, database)
    assert can(user, ReadDatabaseTableOperationType.type, ws, table)
    # Only the path is readable: the rest of the database stays out of reach.
    sibling = data_fixture.create_database_table(database=database)
    assert not can(user, ReadDatabaseTableOperationType.type, ws, sibling)


@pytest.mark.django_db
def test_team_role_applies_to_members_without_a_role(data_fixture):
    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    team = Team.objects.create(name="Editors", workspace=ws)
    TeamHandler()._add_member(team, s["nobody"])
    TeamHandler()._add_member(team, s["viewer"])
    assign(ws, team, "EDITOR", ws)

    # No role: the team role applies.
    assert can(s["nobody"], CreateRowDatabaseTableOperationType.type, ws, table)
    # A role of their own wins over the team on the workspace.
    assert not can(s["viewer"], CreateRowDatabaseTableOperationType.type, ws, table)


@pytest.mark.django_db
def test_team_roles_on_a_scope_are_united(data_fixture):
    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    user = s["nobody"]
    first = Team.objects.create(name="First", workspace=ws)
    second = Team.objects.create(name="Second", workspace=ws)
    for team in (first, second):
        TeamHandler()._add_member(team, user)
    assign(ws, first, "VIEWER", table)
    assign(ws, second, "EDITOR", table)
    assert can(user, CreateRowDatabaseTableOperationType.type, ws, table)


@pytest.mark.django_db
def test_own_role_beats_team_roles_on_the_same_scope(data_fixture):
    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    user = s["nobody"]
    team = Team.objects.create(name="Team", workspace=ws)
    TeamHandler()._add_member(team, user)
    assign(ws, team, "EDITOR", table)
    assign(ws, user, "VIEWER", table)
    assert not can(user, CreateRowDatabaseTableOperationType.type, ws, table)


@pytest.mark.django_db
def test_trashed_teams_are_ignored(data_fixture):
    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    user = s["nobody"]
    team = Team.objects.create(name="Team", workspace=ws)
    TeamHandler()._add_member(team, user)
    assign(ws, team, "EDITOR", ws)
    assert can(user, CreateRowDatabaseTableOperationType.type, ws, table)

    TeamHandler().delete_team(s["admin"], team)
    assert not can(user, CreateRowDatabaseTableOperationType.type, ws, table)


@pytest.mark.django_db
def test_check_multiple_permissions_and_unlisted_operations(data_fixture):
    from baserow.core.types import PermissionCheck

    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    checks = [
        PermissionCheck(s["editor"], ListRowsDatabaseTableOperationType.type, table),
        PermissionCheck(s["editor"], UpdateDatabaseTableOperationType.type, table),
        PermissionCheck(s["editor"], UpdateWorkspaceOperationType.type, ws),
    ]
    result = CoreHandler().check_multiple_permissions(checks, workspace=ws)
    assert result[checks[0]] is True
    assert result[checks[1]] is not True
    assert result[checks[2]] is not True


@pytest.mark.django_db
def test_filter_queryset_follows_the_roles(data_fixture):
    s = setup(data_fixture)
    ws, database = s["workspace"], s["database"]
    hidden = data_fixture.create_database_table(database=database)
    visible = s["table"]

    # A viewer of the workspace with no access to one table.
    assign(ws, s["viewer"], "NO_ACCESS", hidden)
    queryset = CoreHandler().filter_queryset(
        s["viewer"],
        ListRowsDatabaseTableOperationType.type,
        Table.objects.filter(database__workspace=ws),
        workspace=ws,
    )
    assert set(queryset.values_list("id", flat=True)) == {visible.id}

    # Someone without a role sees only the table they were given a role on.
    assign(ws, s["nobody"], "VIEWER", visible)
    queryset = CoreHandler().filter_queryset(
        s["nobody"],
        ListRowsDatabaseTableOperationType.type,
        Table.objects.filter(database__workspace=ws),
        workspace=ws,
    )
    assert set(queryset.values_list("id", flat=True)) == {visible.id}


@pytest.mark.django_db
def test_get_permissions_object(data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    manager = permission_manager_type_registry.get("role")

    admin = manager.get_permissions_object(s["admin"], ws)
    assert admin[UpdateWorkspaceOperationType.type]["default"] is True
    assert admin[UpdateWorkspaceOperationType.type]["exceptions"] == []

    viewer = manager.get_permissions_object(s["viewer"], ws)
    assert viewer[ListApplicationsWorkspaceOperationType.type]["default"] is True
    assert viewer[UpdateWorkspaceOperationType.type]["default"] is False

    # An exception on one table is listed with its id.
    assign(ws, s["viewer"], "EDITOR", s["table"])
    viewer = manager.get_permissions_object(s["viewer"], ws)
    exceptions = viewer[CreateRowDatabaseTableOperationType.type]["exceptions"]
    assert viewer[CreateRowDatabaseTableOperationType.type]["default"] is False
    assert s["table"].id in exceptions


@pytest.mark.django_db
def test_team_operations_per_role(data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    assert can(s["admin"], CreateTeamOperationType.type, ws)
    assert can(s["viewer"], ListTeamsOperationType.type, ws)
    assert not can(s["editor"], CreateTeamOperationType.type, ws)
    assert not can(s["nobody"], ListTeamsOperationType.type, ws)


@pytest.mark.django_db
def test_workspace_role_helpers(data_fixture):
    s = setup(data_fixture)
    manager = permission_manager_type_registry.get("role")
    assert manager.is_workspace_role_uid_valid("COMMENTER", s["workspace"])
    assert not manager.is_workspace_role_uid_valid("READ_ONLY", s["workspace"])
    assert not manager.is_workspace_role_uid_valid("FOO", s["workspace"])
    ws = s["workspace"]
    assert manager.is_workspace_role_upgrade("VIEWER", "ADMIN", ws)
    assert not manager.is_workspace_role_upgrade("ADMIN", "VIEWER", ws)
    assert CoreHandler().get_workspace_role_uid("MEMBER", s["workspace"]) == "BUILDER"
