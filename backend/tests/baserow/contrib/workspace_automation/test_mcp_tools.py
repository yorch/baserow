from django.utils import timezone

import pytest
from asgiref.sync import async_to_sync

from baserow.contrib.workspace_automation import tools
from baserow.contrib.workspace_automation.models import (
    AutomaticSnapshotSchedule,
    DataScan,
    DataScanResult,
)
from baserow.contrib.workspace_automation.scanner import tasks as scanner_tasks
from baserow.contrib.workspace_automation.scanner.handler import DataScanHandler
from baserow.core.exceptions import ApplicationDoesNotExist, IsNotAdminError
from baserow.core.mcp.constants import SCOPE_ADMIN, SCOPE_WORKSPACE
from baserow.core.mcp.registries import mcp_tool_registry
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import ToolInputError

# name: (scope, read_only, destructive)
EXPECTED = {
    "get_automatic_snapshot_schedule": (SCOPE_WORKSPACE, True, False),
    "create_automatic_snapshot_schedule": (SCOPE_WORKSPACE, False, False),
    "update_automatic_snapshot_schedule": (SCOPE_WORKSPACE, False, True),
    "delete_automatic_snapshot_schedule": (SCOPE_WORKSPACE, False, True),
    "admin_list_data_scans": (SCOPE_ADMIN, True, False),
    "admin_list_data_scan_results": (SCOPE_ADMIN, True, False),
    "admin_create_data_scan": (SCOPE_ADMIN, False, False),
    "admin_update_data_scan": (SCOPE_ADMIN, False, True),
    "admin_run_data_scan": (SCOPE_ADMIN, False, False),
    "admin_resolve_data_scan_result": (SCOPE_ADMIN, False, True),
    "admin_delete_data_scan": (SCOPE_ADMIN, False, True),
}


def ctx(user, workspace=None):
    return ToolContext(user=user, workspace=workspace)


@pytest.fixture
def setup(data_fixture):
    admin = data_fixture.create_user()
    member = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=admin)
    data_fixture.create_user_workspace(
        workspace=workspace, user=member, permissions="MEMBER"
    )
    application = data_fixture.create_database_application(
        user=admin, workspace=workspace
    )
    return admin, member, workspace, application


@pytest.mark.django_db
def test_tools_are_registered_with_annotations(data_fixture):
    admin_endpoint = data_fixture.create_mcp_endpoint(
        user=data_fixture.create_user(is_staff=True),
        workspace=None,
        allowed_tools=[n for n, (s, *_) in EXPECTED.items() if s == SCOPE_ADMIN],
    )
    workspace_endpoint = data_fixture.create_mcp_endpoint(
        allowed_tools=[n for n, (s, *_) in EXPECTED.items() if s == SCOPE_WORKSPACE]
    )
    for name, (scope, read_only, destructive) in EXPECTED.items():
        tool = mcp_tool_registry.get(name)
        assert tool.scope == scope
        assert tool.title
        listed = async_to_sync(tool.list)(
            admin_endpoint if scope == SCOPE_ADMIN else workspace_endpoint
        )[0]
        assert listed.annotations.readOnlyHint is read_only
        assert listed.annotations.destructiveHint is destructive
        assert listed.annotations.openWorldHint is (scope == SCOPE_ADMIN)
    listed = {
        t.name for t in async_to_sync(mcp_tool_registry.list_all_tools)(admin_endpoint)
    }
    assert "admin_create_data_scan" in listed
    assert "create_automatic_snapshot_schedule" not in listed


@pytest.mark.django_db
def test_application_schedule_crud(data_fixture, setup):
    admin, _, workspace, application = setup

    overview = tools.get_automatic_snapshot_schedule(
        ctx(admin, workspace), application.id
    )
    assert overview["state"] == "workspace_default"
    assert overview["schedule"] is None

    created = tools.create_automatic_snapshot_schedule(
        ctx(admin, workspace), "DAY", application_id=application.id, hour=3
    )
    assert created["application_id"] == application.id
    assert created["hour"] == 3 and created["enabled"] is True
    assert AutomaticSnapshotSchedule.objects.filter(application=application).exists()

    with pytest.raises(Exception) as error:
        tools.create_automatic_snapshot_schedule(
            ctx(admin, workspace), "DAY", application_id=application.id
        )
    assert type(error.value).__name__ == "AutomaticSnapshotScheduleAlreadyExists"

    updated = tools.update_automatic_snapshot_schedule(
        ctx(admin, workspace), application_id=application.id, enabled=False, hour=5
    )
    assert updated["enabled"] is False and updated["hour"] == 5
    overview = tools.get_automatic_snapshot_schedule(
        ctx(admin, workspace), application.id
    )
    assert overview["state"] == "off"

    with pytest.raises(ToolInputError):
        tools.update_automatic_snapshot_schedule(
            ctx(admin, workspace), application_id=application.id
        )

    result = tools.delete_automatic_snapshot_schedule(
        ctx(admin, workspace), application.id
    )
    assert result == {"deleted": True, "application_id": application.id}
    assert not AutomaticSnapshotSchedule.objects.filter(application=application)


@pytest.mark.django_db
def test_workspace_default_schedule(data_fixture, setup):
    admin, _, workspace, application = setup

    created = tools.create_automatic_snapshot_schedule(
        ctx(admin, workspace), "WEEK", day_of_week=1, hour=2
    )
    assert created["application_id"] is None

    overview = tools.get_automatic_snapshot_schedule(ctx(admin, workspace))
    assert overview["workspace_default"]["interval"] == "WEEK"
    assert overview["application_schedules"] == []
    application_overview = tools.get_automatic_snapshot_schedule(
        ctx(admin, workspace), application.id
    )
    assert application_overview["state"] == "workspace_default"

    tools.update_automatic_snapshot_schedule(ctx(admin, workspace), hour=4)
    assert (
        AutomaticSnapshotSchedule.objects.get(
            workspace=workspace, application=None
        ).hour
        == 4
    )
    tools.delete_automatic_snapshot_schedule(ctx(admin, workspace))
    assert not AutomaticSnapshotSchedule.objects.filter(workspace=workspace)


@pytest.mark.django_db
def test_schedules_are_for_admins_and_the_workspace_only(data_fixture, setup):
    admin, member, workspace, application = setup
    other_application = data_fixture.create_database_application(
        user=data_fixture.create_user()
    )

    from baserow.core.exceptions import PermissionDenied

    with pytest.raises(PermissionDenied):
        tools.get_automatic_snapshot_schedule(ctx(member, workspace), application.id)
    with pytest.raises(PermissionDenied):
        tools.create_automatic_snapshot_schedule(ctx(member, workspace), "DAY")
    with pytest.raises(ApplicationDoesNotExist):
        tools.get_automatic_snapshot_schedule(
            ctx(admin, workspace), other_application.id
        )


@pytest.mark.django_db
def test_data_scan_crud_and_run(
    data_fixture, monkeypatch, django_capture_on_commit_callbacks
):
    staff = data_fixture.create_user(is_staff=True)
    started = []
    monkeypatch.setattr(
        scanner_tasks.run_data_scan, "delay", lambda scan_id: started.append(scan_id)
    )

    scan = tools.admin_create_data_scan(
        ctx(staff), name="IBANs", scan_type="pattern", pattern="AADD"
    )
    assert scan["name"] == "IBANs" and scan["frequency"] == "manual"
    scan_id = scan["id"]

    listed = tools.admin_list_data_scans(ctx(staff), search="iban")
    assert listed["count"] == 1 and listed["results"][0]["id"] == scan_id
    assert tools.admin_list_data_scans(ctx(staff), search="nothing")["count"] == 0

    updated = tools.admin_update_data_scan(
        ctx(staff), scan_id, name="Bank", frequency="daily"
    )
    assert updated["name"] == "Bank" and updated["frequency"] == "daily"
    with pytest.raises(ToolInputError):
        tools.admin_update_data_scan(ctx(staff), scan_id)

    with django_capture_on_commit_callbacks(execute=True):
        running = tools.admin_run_data_scan(ctx(staff), scan_id)
    assert running["is_running"] is True
    assert started == [scan_id]

    DataScan.objects.filter(id=scan_id).update(is_running=False)
    table = data_fixture.create_database_table(user=staff)
    field = data_fixture.create_text_field(table=table)
    now = timezone.now()
    result = DataScanResult.objects.create(
        scan_id=scan_id,
        table=table,
        field=field,
        row_id=1,
        matched_value="NL12",
        first_identified_on=now,
        last_identified_on=now,
    )
    results = tools.admin_list_data_scan_results(ctx(staff), scan_id=scan_id)
    assert [r["id"] for r in results["results"]] == [result.id]
    assert tools.admin_list_data_scan_results(ctx(staff), search="zzz")["count"] == 0

    resolved = tools.admin_resolve_data_scan_result(ctx(staff), result.id)
    assert resolved == {"resolved": True, "result_id": result.id}
    assert not DataScanResult.objects.filter(id=result.id).exists()

    deleted = tools.admin_delete_data_scan(ctx(staff), scan_id)
    assert deleted == {"deleted": True, "scan_id": scan_id}
    assert not DataScan.objects.filter(id=scan_id).exists()


@pytest.mark.django_db
def test_data_scan_input_errors(data_fixture):
    staff = data_fixture.create_user(is_staff=True)
    with pytest.raises(ToolInputError, match="pattern"):
        tools.admin_create_data_scan(ctx(staff), name="x", scan_type="pattern")
    scan = DataScanHandler().create_scan(None, "s", "pattern", pattern="DD")
    DataScan.objects.filter(id=scan.id).update(is_running=True)
    from baserow.contrib.workspace_automation.scanner.exceptions import (
        DataScanAlreadyRunning,
    )

    with pytest.raises(DataScanAlreadyRunning):
        tools.admin_delete_data_scan(ctx(staff), scan.id)


@pytest.mark.django_db
def test_data_scan_tools_are_staff_only(data_fixture):
    user = data_fixture.create_user()
    with pytest.raises(IsNotAdminError):
        tools.admin_list_data_scans(ctx(user))
    with pytest.raises(IsNotAdminError):
        tools.admin_create_data_scan(
            ctx(user), name="x", scan_type="pattern", pattern="D"
        )
