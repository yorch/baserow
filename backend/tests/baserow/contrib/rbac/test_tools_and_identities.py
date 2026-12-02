import pytest

from baserow.contrib.rbac import tools
from baserow.contrib.rbac.mcp import MCP_TOOL_TYPES
from baserow.contrib.rbac.models import RoleAssignment, Team, TeamSubject
from baserow.contrib.rbac.teams import SubjectReference, TeamHandler
from baserow.core.exceptions import PermissionException
from baserow.core.identities.handler import IdentityHandler
from baserow.core.identities.service import IdentityService
from baserow.core.mcp.registries import mcp_tool_registry
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import ToolFailedError

from .helpers import assign, can, setup


def context(user, workspace):
    return ToolContext(user=user, workspace=workspace)


@pytest.mark.django_db
def test_mcp_tools_are_registered_without_collisions():
    names = [tool.type for tool in MCP_TOOL_TYPES]
    assert len(names) == len(set(names))
    for name in names:
        tool = mcp_tool_registry.get(name)
        assert tool.input_schema
        assert tool.title
    assert mcp_tool_registry.get("list_teams").read_only is True
    assert mcp_tool_registry.get("delete_team").destructive is True
    assert mcp_tool_registry.get("create_team").read_only is False


@pytest.mark.django_db
def test_team_tools(data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    ctx = context(s["admin"], ws)

    team = tools.create_team(ctx, "Support", "VIEWER")
    assert team["name"] == "Support"
    assert team["default_role"] == "VIEWER"

    updated = tools.update_team(ctx, team["id"], "Helpdesk", "EDITOR")
    assert updated["name"] == "Helpdesk"
    assert updated["default_role"] == "EDITOR"

    tools.add_team_member(ctx, team["id"], user_id=s["viewer"].id)
    tools.add_team_member(ctx, team["id"], email=s["editor"].email)
    members = tools.list_team_members(ctx, team["id"])
    assert members["count"] == 2
    assert {m["email"] for m in members["results"]} == {
        s["viewer"].email,
        s["editor"].email,
    }

    listed = tools.list_teams(ctx)
    assert listed["count"] == 1
    assert listed["results"][0]["member_count"] == 2
    assert tools.get_team(ctx, team["id"])["id"] == team["id"]

    tools.remove_team_member(ctx, team["id"], members["results"][0]["id"])
    assert tools.list_team_members(ctx, team["id"])["count"] == 1

    invitation = tools.invite_to_team(ctx, team["id"], "New@Example.com")
    assert invitation["email"] == "new@example.com"
    link = tools.create_team_invitation_link(ctx, team["id"], "Link")
    assert link["slug"]
    assert tools.delete_team_invitation_link(ctx, team["id"], link["id"])["deleted"]

    assert tools.delete_team(ctx, team["id"])["deleted"] is True
    assert tools.list_teams(ctx)["count"] == 0


@pytest.mark.django_db
def test_team_tools_report_failures(data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    ctx = context(s["admin"], ws)
    tools.create_team(ctx, "Same")
    with pytest.raises(ToolFailedError):
        tools.create_team(ctx, "Same")
    with pytest.raises(ToolFailedError):
        tools.get_team(ctx, 99999)
    with pytest.raises(ToolFailedError):
        tools.create_team(ctx, "Other", "NOPE")

    # A team of another workspace is not found.
    other = data_fixture.create_workspace(user=s["admin"])
    foreign = TeamHandler().create_team(s["admin"], other, "Foreign")
    with pytest.raises(ToolFailedError):
        tools.get_team(ctx, foreign.id)

    with pytest.raises(PermissionException):
        tools.create_team(context(s["editor"], ws), "Nope")


@pytest.mark.django_db
def test_role_tools(data_fixture):
    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    ctx = context(s["admin"], ws)

    roles = {r["uid"]: r for r in tools.list_roles(ctx)}
    assert "READ_ONLY" not in roles and "FIELD_PERMISSION_EDITOR" not in roles
    assert roles["NO_ROLE_LOW_PRIORITY"]["workspace_only"] is True
    assert list(roles)[0] == "NO_ACCESS" or "NO_ACCESS" in roles

    result = tools.assign_role(
        ctx, "user", s["viewer"].id, "database_table", table.id, "EDITOR"
    )
    assert result["role"] == "EDITOR"
    assignments = tools.list_role_assignments(ctx, "database_table", table.id)
    assert assignments == [
        {"subject_type": "user", "subject_id": s["viewer"].id, "role": "EDITOR"}
    ]
    access = {
        a["user_id"]: a
        for a in tools.list_effective_access(ctx, "database_table", table.id)
    }
    assert access[s["viewer"].id]["role"] == "EDITOR"

    tools.assign_role(ctx, "user", s["viewer"].id, "database_table", table.id, None)
    assert not RoleAssignment.objects.exists()

    team = tools.create_team(ctx, "Team")
    tools.assign_role(
        ctx, "team", team["id"], "application", s["database"].id, "VIEWER"
    )
    assert RoleAssignment.objects.filter(
        subject_id=team["id"], scope_id=s["database"].id
    ).exists()

    with pytest.raises(ToolFailedError):
        tools.assign_role(
            ctx, "user", s["admin"].id, "application", s["database"].id, "VIEWER"
        )
    with pytest.raises(ToolFailedError):
        tools.assign_role(ctx, "user", s["viewer"].id, "application", 99999, "VIEWER")
    with pytest.raises(PermissionException):
        tools.assign_role(
            context(s["builder"], ws),
            "user",
            s["viewer"].id,
            "application",
            s["database"].id,
            "VIEWER",
        )


@pytest.mark.django_db
def test_invite_with_role_tool(data_fixture):
    s = setup(data_fixture)
    ctx = context(s["admin"], s["workspace"])
    result = tools.invite_with_role_on_object(
        ctx, "guest@example.com", "VIEWER", "database_table", s["table"].id
    )
    assert result["role"] == "VIEWER"
    with pytest.raises(ToolFailedError):
        tools.invite_with_role_on_object(
            ctx, "guest@example.com", "NOPE", "database_table", s["table"].id
        )


@pytest.mark.django_db
def test_identity_teams_and_default_role(data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    team = TeamHandler().create_team(s["admin"], ws, "Team")
    identity = IdentityService().create_identity(
        s["admin"], ws, name="Bot", team_ids=[team.id]
    )
    # Identities start without access, whatever the workspace default.
    assert IdentityHandler.get_role_uid(identity) == "NO_ACCESS"
    assert TeamSubject.objects.filter(team=team, subject_id=identity.id).exists()

    IdentityService().update_identity(s["admin"], identity, team_ids=[])
    assert not TeamSubject.objects.filter(team=team, subject_id=identity.id).exists()

    identity = IdentityService().create_identity(
        s["admin"], ws, name="Bot 2", role_uid="COMMENTER"
    )
    assert IdentityHandler.get_role_uid(identity) == "COMMENTER"


@pytest.mark.django_db
def test_identity_can_be_scoped_to_applications(data_fixture):
    s = setup(data_fixture)
    ws, database = s["workspace"], s["database"]
    other = data_fixture.create_database_application(workspace=ws)
    service = IdentityService()
    assert service.can_create_scoped_identity(s["admin"], ws)

    identity = service.create_scoped_identity(s["admin"], ws, "Scoped")
    service.scope_identity(
        s["admin"], identity, [database, other], [(database.id, "EDITOR")]
    )
    assert can_list(identity, ws, database)
    assert not can_list(identity, ws, other)
    assert RoleAssignment.objects.filter(subject_id=identity.id).count() == 1


def can_list(identity, workspace, database):
    from baserow.core.operations import ReadApplicationOperationType

    return can(identity, ReadApplicationOperationType.type, workspace, database)


@pytest.mark.django_db
def test_identity_roles_listing(data_fixture):
    from baserow.contrib.rbac.identities import IdentityTeamsExtensionType

    s = setup(data_fixture)
    ws, database = s["workspace"], s["database"]
    identity = data_fixture.create_identity(workspace=ws)
    assign(ws, identity, "VIEWER", database)
    extension = IdentityTeamsExtensionType()
    roles = extension.get_application_roles(identity)
    assert roles == [(database.id, "VIEWER")]
    assert extension.filter_readable_application_roles(roles, s["admin"], ws) == roles
    assert extension.filter_readable_application_roles(roles, s["editor"], ws) == []
    assert extension.role_uid_exists("EDITOR", ws)
    assert not extension.role_uid_exists("READ_ONLY", ws)
    assert extension.get_default_role_uid(ws) == "NO_ACCESS"


@pytest.mark.django_db
def test_team_subject_type_queries(data_fixture):
    from baserow.core.registries import subject_type_registry

    s = setup(data_fixture)
    ws = s["workspace"]
    team = TeamHandler().create_team(
        s["admin"], ws, "Alpha", subjects=[SubjectReference(subject_id=s["viewer"].id)]
    )
    TeamHandler().create_team(s["admin"], ws, "Beta")
    subject_type = subject_type_registry.get("baserow_enterprise.Team")

    rows = list(subject_type.get_options_queryset(ws, search="alp"))
    assert [r["subject_name"] for r in rows] == ["Alpha"]
    assert rows[0]["subject_count"] == 1
    assert len(list(subject_type.get_options_queryset(ws, exclude_ids=[team.id]))) == 1
    assert subject_type.are_in_workspace([team], ws) == [True]
    other = data_fixture.create_workspace()
    assert subject_type.are_in_workspace([team], other) == [False]
    assert [u.id for u in subject_type.get_users_included_in_subject(team)] == [
        s["viewer"].id
    ]
    assert Team.objects.count() == 2
