import pytest

from baserow.core.exceptions import (
    ApplicationDoesNotExist,
    PermissionException,
    UserNotInWorkspace,
    WorkspaceUserIsLastAdmin,
)
from baserow.core.mcp.registries import mcp_tool_registry
from baserow.core.models import (
    Application,
    Workspace,
    WorkspaceInvitation,
    WorkspaceUser,
)
from baserow.core.tools import ToolContext
from baserow.core.tools import workspace_management as wm
from baserow.core.tools.errors import ToolFailedError


def _ctx(user, workspace):
    return ToolContext(user=user, workspace=workspace)


@pytest.fixture
def setup(data_fixture):
    admin = data_fixture.create_user()
    member = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=admin, name="Team")
    data_fixture.create_user_workspace(
        user=member, workspace=workspace, permissions="MEMBER"
    )
    return admin, member, workspace


def test_management_tools_are_registered_in_the_workspace_scope_with_metadata():
    names = {
        "list_workspaces",
        "create_workspace",
        "update_workspace",
        "leave_workspace",
        "delete_workspace",
        "list_workspace_members",
        "update_workspace_member",
        "remove_workspace_member",
        "list_workspace_invitations",
        "create_workspace_invitation",
        "delete_workspace_invitation",
        "delete_workspace_application",
        "duplicate_workspace_application",
        "export_workspace_applications",
        "list_snapshots",
        "create_snapshot",
        "restore_snapshot",
        "delete_snapshot",
        "list_webhooks",
        "create_webhook",
        "update_webhook",
        "delete_webhook",
        "list_api_tokens",
        "create_api_token",
        "update_api_token",
        "delete_api_token",
        "list_integrations",
        "create_integration",
        "update_integration",
        "delete_integration",
        "list_notifications",
        "mark_notifications_read",
        "get_job",
    }
    for name in names:
        tool = mcp_tool_registry.match_by_name(name)
        assert tool is not None, name
        assert tool.scope == "workspace"
        assert tool.group.startswith("workspace_management_")
        if name.startswith(("list_", "get_")):
            assert tool.read_only and not tool.destructive
        if name.startswith(("delete_", "leave_", "remove_")):
            assert tool.destructive and not tool.read_only
        else:
            assert not (tool.read_only and tool.destructive)


@pytest.mark.django_db
def test_list_workspaces_returns_only_the_bound_workspace(data_fixture, setup):
    admin, member, workspace = setup
    data_fixture.create_workspace(user=admin, name="Other")

    result = wm.list_workspaces(_ctx(member, workspace))

    assert [(w["id"], w["name"], w["permissions"]) for w in result] == [
        (workspace.id, "Team", "MEMBER")
    ]
    assert result[0]["member_count"] == 2


@pytest.mark.django_db
def test_create_update_and_delete_workspace(data_fixture, setup):
    admin, member, workspace = setup

    created = wm.create_workspace(_ctx(admin, workspace), "Brand new")
    assert Workspace.objects.get(id=created["id"]).name == "Brand new"

    assert wm.update_workspace(_ctx(admin, workspace), "Renamed")["name"] == "Renamed"
    with pytest.raises(PermissionException):
        wm.update_workspace(_ctx(member, workspace), "Nope")
    workspace.refresh_from_db()
    assert workspace.name == "Renamed"

    with pytest.raises(PermissionException):
        wm.delete_workspace(_ctx(member, workspace))
    assert wm.delete_workspace(_ctx(admin, workspace))["deleted"] is True
    assert not Workspace.objects.filter(id=workspace.id).exists()


@pytest.mark.django_db
def test_leave_workspace_and_the_last_admin(data_fixture, setup):
    admin, member, workspace = setup

    assert wm.leave_workspace(_ctx(member, workspace))["left"] is True
    assert not WorkspaceUser.objects.filter(user=member, workspace=workspace).exists()
    with pytest.raises(WorkspaceUserIsLastAdmin):
        wm.leave_workspace(_ctx(admin, workspace))


@pytest.mark.django_db
def test_members_are_listed_and_only_admins_change_roles(data_fixture, setup):
    admin, member, workspace = setup

    members = wm.list_workspace_members(_ctx(admin, workspace))
    assert {m["email"]: m["permissions"] for m in members} == {
        admin.email: "ADMIN",
        member.email: "MEMBER",
    }
    # Everybody with access to the workspace sees who else is in it.
    assert len(wm.list_workspace_members(_ctx(member, workspace))) == 2

    membership = next(m for m in members if m["email"] == member.email)
    with pytest.raises(PermissionException):
        wm.update_workspace_member(_ctx(member, workspace), membership["id"], "ADMIN")
    changed = wm.update_workspace_member(
        _ctx(admin, workspace), membership["id"], "ADMIN"
    )
    assert changed["permissions"] == "ADMIN"

    own = next(m for m in members if m["email"] == admin.email)
    with pytest.raises(ToolFailedError, match="own role"):
        wm.update_workspace_member(_ctx(admin, workspace), own["id"], "MEMBER")
    with pytest.raises(ToolFailedError, match="isn't available"):
        wm.update_workspace_member(_ctx(admin, workspace), membership["id"], "NOPE")


@pytest.mark.django_db
def test_remove_member_checks_permissions_and_the_workspace(data_fixture, setup):
    admin, member, workspace = setup
    other_workspace = data_fixture.create_workspace(user=data_fixture.create_user())
    foreign = WorkspaceUser.objects.get(workspace=other_workspace)
    membership = WorkspaceUser.objects.get(user=member, workspace=workspace)

    with pytest.raises(PermissionException):
        wm.remove_workspace_member(_ctx(member, workspace), membership.id)
    # A member of another workspace is not found, even for an admin.
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        wm.remove_workspace_member(_ctx(admin, workspace), foreign.id)
    with pytest.raises(ToolFailedError, match="leave_workspace"):
        wm.remove_workspace_member(
            _ctx(admin, workspace),
            WorkspaceUser.objects.get(user=admin, workspace=workspace).id,
        )

    wm.remove_workspace_member(_ctx(admin, workspace), membership.id)
    assert not WorkspaceUser.objects.filter(id=membership.id).exists()


@pytest.mark.django_db
def test_invitations_lifecycle_and_permissions(data_fixture, setup):
    admin, member, workspace = setup

    created = wm.create_workspace_invitation(
        _ctx(admin, workspace), "new@example.com", "MEMBER"
    )
    assert created["email"] == "new@example.com"
    assert [i["id"] for i in wm.list_workspace_invitations(_ctx(admin, workspace))] == [
        created["id"]
    ]
    with pytest.raises(PermissionException):
        wm.list_workspace_invitations(_ctx(member, workspace))
    with pytest.raises(PermissionException):
        wm.create_workspace_invitation(
            _ctx(member, workspace), "x@example.com", "ADMIN"
        )

    updated = wm.update_workspace_invitation(
        _ctx(admin, workspace), created["id"], "ADMIN"
    )
    assert updated["permissions"] == "ADMIN"

    other = data_fixture.create_workspace(user=data_fixture.create_user())
    foreign = data_fixture.create_workspace_invitation(workspace=other)
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        wm.delete_workspace_invitation(_ctx(admin, workspace), foreign.id)

    wm.delete_workspace_invitation(_ctx(admin, workspace), created["id"])
    assert not WorkspaceInvitation.objects.filter(id=created["id"]).exists()


@pytest.mark.django_db
def test_delete_application_respects_the_workspace_and_role(data_fixture, setup):
    admin, member, workspace = setup
    database = data_fixture.create_database_application(workspace=workspace)
    other = data_fixture.create_database_application(
        workspace=data_fixture.create_workspace(user=admin)
    )

    with pytest.raises(ApplicationDoesNotExist):
        wm.delete_workspace_application(_ctx(admin, workspace), other.id)
    stranger = data_fixture.create_user()
    with pytest.raises(ApplicationDoesNotExist):
        wm.delete_workspace_application(_ctx(stranger, workspace), database.id)

    assert wm.delete_workspace_application(_ctx(admin, workspace), database.id) == {
        "deleted": True,
        "application_id": database.id,
    }
    assert Application.objects.filter(id=database.id).count() == 0
    assert Application.objects_and_trash.filter(id=database.id, trashed=True).exists()


@pytest.mark.django_db
def test_duplicate_and_export_start_jobs_for_applications_of_the_workspace(
    data_fixture, setup
):
    admin, member, workspace = setup
    database = data_fixture.create_database_application(workspace=workspace)
    other = data_fixture.create_database_application(
        workspace=data_fixture.create_workspace(user=admin)
    )

    job = wm.duplicate_workspace_application(_ctx(admin, workspace), database.id)
    assert job["type"] == "duplicate_application"
    assert wm.get_job(_ctx(admin, workspace), job["id"])["id"] == job["id"]
    # Jobs belong to the user who started them.
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        wm.get_job(_ctx(member, workspace), job["id"])

    with pytest.raises(ApplicationDoesNotExist):
        wm.duplicate_workspace_application(_ctx(admin, workspace), other.id)
    with pytest.raises(ApplicationDoesNotExist):
        wm.export_workspace_applications(_ctx(admin, workspace), [other.id])

    export = wm.export_workspace_applications(_ctx(admin, workspace), [database.id])
    assert export["type"] == "export_applications"


@pytest.mark.django_db
def test_snapshots_are_scoped_to_the_workspace(data_fixture, setup):
    admin, member, workspace = setup
    database = data_fixture.create_database_application(workspace=workspace)
    snapshot = data_fixture.create_snapshot(
        user=admin,
        name="Backup",
        snapshot_from_application=database,
    )
    other_workspace = data_fixture.create_workspace(user=admin)
    other_database = data_fixture.create_database_application(workspace=other_workspace)
    foreign = data_fixture.create_snapshot(
        user=admin,
        name="Foreign",
        snapshot_from_application=other_database,
    )

    listed = wm.list_snapshots(_ctx(admin, workspace), database.id)
    assert [(s["id"], s["name"]) for s in listed] == [(snapshot.id, "Backup")]
    with pytest.raises(ApplicationDoesNotExist):
        wm.list_snapshots(_ctx(admin, workspace), other_database.id)
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        wm.restore_snapshot(_ctx(admin, workspace), foreign.id)
    with pytest.raises(ToolFailedError, match="doesn't exist"):
        wm.delete_snapshot(_ctx(admin, workspace), foreign.id)


@pytest.mark.django_db
def test_integrations_hide_credentials_and_stay_in_the_workspace(data_fixture, setup):
    admin, member, workspace = setup
    database = data_fixture.create_builder_application(workspace=workspace)

    created = wm.create_integration(
        _ctx(admin, workspace), database.id, "local_baserow", "Local"
    )
    assert created["type"] == "local_baserow" and created["name"] == "Local"
    assert [
        i["id"] for i in wm.list_integrations(_ctx(admin, workspace), database.id)
    ] == [created["id"]]

    renamed = wm.update_integration(_ctx(admin, workspace), created["id"], "Renamed")
    assert renamed["name"] == "Renamed"

    foreign = data_fixture.create_local_baserow_integration(
        application=data_fixture.create_builder_application(
            workspace=data_fixture.create_workspace(user=admin)
        )
    )
    with pytest.raises(ApplicationDoesNotExist):
        wm.delete_integration(_ctx(admin, workspace), foreign.id)

    wm.delete_integration(_ctx(admin, workspace), created["id"])
    assert wm.list_integrations(_ctx(admin, workspace), database.id) == []


@pytest.mark.django_db
def test_notifications_are_listed_and_marked_read(data_fixture, setup):
    from baserow.core.notifications.handler import NotificationHandler
    from tests.baserow.core.notifications.utils import (
        custom_notification_types_registered,
    )

    admin, member, workspace = setup
    with custom_notification_types_registered() as (test_type, _):
        NotificationHandler.create_direct_notification_for_users(
            notification_type=test_type.type,
            recipients=[admin],
            data={"hello": "world"},
            workspace=workspace,
            sender=member,
        )
    ctx = _ctx(admin, workspace)

    listed = wm.list_notifications(ctx)
    assert listed["count"] == 1 and listed["results"][0]["read"] is False
    assert listed["results"][0]["sender"] == member.first_name
    notification_id = listed["results"][0]["id"]

    assert wm.list_notifications(ctx, unread_only=True)["count"] == 1
    wm.mark_notifications_read(ctx, [notification_id])
    assert wm.list_notifications(ctx, unread_only=True)["count"] == 0
    with pytest.raises(ToolFailedError, match="not found"):
        wm.mark_notifications_read(ctx, [999999])
    assert wm.mark_notifications_read(ctx)["marked_read"] == "all"


@pytest.mark.django_db
def test_a_user_outside_the_workspace_is_refused(data_fixture, setup):
    admin, member, workspace = setup
    stranger = data_fixture.create_user()

    with pytest.raises(UserNotInWorkspace):
        wm.list_workspace_members(_ctx(stranger, workspace))
