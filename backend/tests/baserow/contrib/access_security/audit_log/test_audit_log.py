from datetime import datetime, timedelta, timezone

from django.test.utils import override_settings
from django.urls import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_202_ACCEPTED,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
)

from baserow.contrib.access_security.audit_log.constants import EXPORT_JOB_TYPE
from baserow.contrib.access_security.audit_log.job_types import (
    normalize_exclude_columns,
)
from baserow.contrib.access_security.audit_log.tasks import delete_old_entries
from baserow.contrib.access_security.models import AuditLogEntry, AuditLogExportJob
from baserow.contrib.access_security.tools import (
    admin_export_audit_log,
    admin_get_audit_log_export,
    admin_list_audit_log,
    list_audit_log,
)
from baserow.core.action.handler import ActionHandler
from baserow.core.action.registries import action_type_registry
from baserow.core.actions import CreateWorkspaceActionType, UpdateWorkspaceActionType
from baserow.core.exceptions import PermissionException
from baserow.core.jobs.handler import JobHandler
from baserow.core.storage import get_default_storage
from baserow.core.tools import ToolContext
from baserow.core.tools.errors import ToolInputError

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)


def auth(data_fixture, user):
    return {"HTTP_AUTHORIZATION": f"JWT {data_fixture.generate_token(user)}"}


def create_entry(**kwargs):
    values = {
        "actor_id": 1,
        "actor_name": "Jane",
        "action_type": "create_group",
        "action_timestamp": NOW,
        "original_action_short_descr": "Create workspace",
        "original_action_long_descr": 'Workspace "%(workspace_name)s" created',
        "original_action_context_descr": "",
        "action_params": {"workspace_name": "Alpha"},
    }
    values.update(kwargs)
    return AuditLogEntry.objects.create(**values)


@pytest.fixture
def setup(data_fixture):
    staff = data_fixture.create_user(is_staff=True, session_id="staff")
    admin = data_fixture.create_user(session_id="admin")
    member = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=admin, members=[member])
    other_workspace = data_fixture.create_workspace()
    return {
        "staff": staff,
        "admin": admin,
        "member": member,
        "workspace": workspace,
        "other_workspace": other_workspace,
    }


@pytest.mark.django_db
@pytest.mark.undo_redo
def test_entries_are_created_for_do_undo_and_redo(setup):
    admin = setup["admin"]
    workspace = setup["workspace"]
    action_type_registry.get_by_type(UpdateWorkspaceActionType).do(
        admin, workspace, "Renamed"
    )
    scope = UpdateWorkspaceActionType.scope()
    ActionHandler.undo(admin, [scope], "admin")
    ActionHandler.redo(admin, [scope], "admin")

    entries = list(
        AuditLogEntry.objects.filter(action_type="update_group").order_by("id")
    )
    assert [e.action_command_type for e in entries] == ["DO", "UNDO", "REDO"]
    assert entries[0].actor_id == admin.id
    assert entries[0].actor_type == "auth.User"
    assert entries[0].actor_user_type == "human"
    assert entries[0].workspace_id == workspace.id
    assert entries[0].actor_name
    assert entries[0].action_uuid
    assert entries[0].original_action_short_descr == "Update group"
    assert entries[1].action_uuid != entries[2].action_uuid


@pytest.mark.django_db
def test_entry_without_workspace_and_ip(setup):
    admin = setup["admin"]
    admin.remote_addr_ip = "10.1.2.3"
    action_type_registry.get_by_type(CreateWorkspaceActionType).do(admin, "Mine")
    entry = AuditLogEntry.objects.get(action_type="create_group")
    assert entry.ip_address == "10.1.2.3"
    assert entry.workspace_name


@pytest.mark.django_db
def test_rendering_survives_missing_params_and_removed_action_types():
    from baserow.contrib.access_security.audit_log.rendering import (
        render_description,
        render_type,
    )

    entry = create_entry(
        action_type="a_type_that_was_removed",
        action_params={},
        original_action_short_descr="Old action",
        original_action_long_descr='Did "%(name)s" in %(place)s',
        action_command_type="UNDO",
    )
    assert render_type(entry) == "Old action"
    assert render_description(entry) == 'UNDONE: Did "%(name)s" in %(place)s'
    entry.action_command_type = "REDO"
    entry.action_params = {"name": "x"}
    assert render_description(entry) == 'REDONE: Did "x" in %(place)s'


@pytest.mark.django_db
def test_list_filters_and_sorting(setup, data_fixture, api_client):
    ws = setup["workspace"]
    create_entry(workspace_id=ws.id, workspace_name=ws.name, actor_id=5)
    create_entry(
        workspace_id=ws.id,
        workspace_name=ws.name,
        actor_id=6,
        action_type="update_group",
        action_timestamp=NOW + timedelta(days=1),
    )
    create_entry(workspace_id=setup["other_workspace"].id, actor_id=5)
    url = reverse("api:access_security_audit_log:list")
    headers = auth(data_fixture, setup["staff"])

    def ids(**params):
        response = api_client.get(url, params, **headers)
        assert response.status_code == HTTP_200_OK, response.json()
        return [r["actor"]["id"] for r in response.json()["results"]]

    assert ids() == [6, 5, 5]
    assert ids(sorts="timestamp")[-1] == 6
    assert ids(workspace_id=ws.id) == [6, 5]
    assert ids(actor_id=5, actor_type="auth.User") == [5, 5]
    assert ids(user_id=6) == [6]
    assert ids(action_type="update_group") == [6]
    assert ids(from_timestamp=(NOW + timedelta(hours=1)).isoformat()) == [6]
    assert ids(to_timestamp=(NOW + timedelta(hours=1)).isoformat()) == [5, 5]
    assert ids(workspace_id=ws.id, actor_id=5, actor_type="auth.User") == [5]

    response = api_client.get(url, {"actor_id": 5}, **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert "actor_type" in response.json()["detail"]
    response = api_client.get(url, {"sorts": "action_type"}, **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_list_item_shape(setup, data_fixture, api_client):
    ws = setup["workspace"]
    create_entry(
        workspace_id=ws.id,
        workspace_name="Alpha",
        actor_user_type="human",
        ip_address="1.2.3.4",
    )
    response = api_client.get(
        reverse("api:access_security_audit_log:list"),
        **auth(data_fixture, setup["staff"]),
    )
    item = response.json()["results"][0]
    assert item["user"] == "Jane (1)"
    assert item["workspace"] == f"Alpha ({ws.id})"
    assert item["actor"] == {
        "user_type": "human",
        "id": 1,
        "type": "auth.User",
        "name": "Jane",
    }
    assert (
        item["type"] == action_type_registry.get("create_group").get_short_description()
    )
    assert item["description"] == 'Workspace "Alpha" created'
    assert item["ip_address"] == "1.2.3.4"


@pytest.mark.django_db
def test_permission_matrix(setup, data_fixture, api_client):
    ws = setup["workspace"]
    create_entry(workspace_id=ws.id)
    for name in ("list", "actors", "action_types"):
        url = reverse(f"api:access_security_audit_log:{name}")
        # Staff can read the whole instance.
        response = api_client.get(url, **auth(data_fixture, setup["staff"]))
        assert response.status_code == HTTP_200_OK
        # The admin of a workspace reads its own log.
        response = api_client.get(
            url, {"workspace_id": ws.id}, **auth(data_fixture, setup["admin"])
        )
        assert response.status_code == HTTP_200_OK
        # But not the instance, another workspace, or as a plain member.
        response = api_client.get(url, **auth(data_fixture, setup["admin"]))
        assert response.status_code == HTTP_403_FORBIDDEN
        response = api_client.get(
            url,
            {"workspace_id": setup["other_workspace"].id},
            **auth(data_fixture, setup["admin"]),
        )
        assert response.status_code in (HTTP_400_BAD_REQUEST, HTTP_401_UNAUTHORIZED)
        response = api_client.get(
            url, {"workspace_id": ws.id}, **auth(data_fixture, setup["member"])
        )
        assert response.status_code == HTTP_401_UNAUTHORIZED
        response = api_client.get(
            url, {"workspace_id": 99999}, **auth(data_fixture, setup["staff"])
        )
        assert response.status_code == HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_admin_mount_behaves_the_same(setup, data_fixture, api_client):
    create_entry()
    response = api_client.get(
        reverse("api:access_security_admin_audit_log:list"),
        **auth(data_fixture, setup["staff"]),
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["results"]


@pytest.mark.django_db
def test_action_types(setup, data_fixture, api_client):
    url = reverse("api:access_security_audit_log:action_types")
    headers = auth(data_fixture, setup["staff"])
    body = api_client.get(url, **headers).json()
    values = [o["value"] for o in body["results"]]
    assert values == sorted(values)
    ids = {o["id"] for o in body["results"]}
    assert {"delete_group", "order_groups", "create_group"} <= ids

    body = api_client.get(
        url, {"workspace_id": setup["workspace"].id}, **headers
    ).json()
    ids = {o["id"] for o in body["results"]}
    assert "delete_group" not in ids and "order_groups" not in ids

    body = api_client.get(url, {"search": "create workspace"}, **headers).json()
    assert all("create workspace" in o["value"].lower() for o in body["results"])
    assert body["count"] >= 1


@pytest.mark.django_db
def test_actors_include_deleted_users(setup, data_fixture, api_client):
    user = data_fixture.create_user(first_name="Gone", is_active=False)
    url = reverse("api:access_security_audit_log:actors")
    headers = auth(data_fixture, setup["staff"])
    body = api_client.get(url, {"search": user.email}, **headers).json()
    assert body["results"][0]["id"] == f"auth.User:{user.id}"
    assert body["results"][0]["actor_id"] == user.id

    body = api_client.get(url, {"size": 2}, **headers).json()
    assert len(body["results"]) == 2


def start_export(user, **values):
    return JobHandler().create_and_start_job(user, EXPORT_JOB_TYPE, sync=True, **values)


def read_export(job):
    from baserow.contrib.database.export.handler import ExportHandler

    path = ExportHandler.export_file_path(job.exported_file_name)
    with get_default_storage().open(path, "rb") as file:
        return file.read()


@pytest.mark.django_db
def test_csv_export(setup):
    ws = setup["workspace"]
    create_entry(workspace_id=ws.id, workspace_name="Alpha", actor_id=5)
    create_entry(workspace_id=setup["other_workspace"].id, actor_id=6)
    job = start_export(setup["staff"], filter_workspace_id=ws.id)
    assert job.state == "finished"
    content = read_export(job)
    assert content.startswith(b"\xef\xbb\xbf")
    lines = content.decode("utf-8-sig").strip().splitlines()
    assert lines[0].startswith("Group Name,Group ID,Action Type,Description")
    assert len(lines) == 2
    assert "Alpha" in lines[1]
    assert job.url
    assert job.workspace_id is None

    from baserow.contrib.access_security.audit_log.job_types import (
        AuditLogExportJobType,
    )
    from baserow.contrib.database.export.handler import ExportHandler

    path = ExportHandler.export_file_path(job.exported_file_name)
    assert get_default_storage().exists(path)
    AuditLogExportJobType().before_delete(job)
    assert not get_default_storage().exists(path)
    # A file that is already gone doesn't fail the deletion.
    AuditLogExportJobType().before_delete(job)


@pytest.mark.django_db
def test_csv_export_options_and_workspace_admin(setup):
    ws = setup["workspace"]
    create_entry(workspace_id=ws.id, workspace_name="Alpha")
    job = start_export(
        setup["admin"],
        filter_workspace_id=ws.id,
        csv_column_separator=";",
        export_charset="utf-8",
        exclude_columns="user_email,ip_address,description",
        csv_first_row_header=True,
    )
    assert job.workspace_id == ws.id
    lines = read_export(job).decode("utf-8-sig").strip().splitlines()
    assert lines[0] == (
        "Group Name;Group ID;Action Type;Timestamp;Actor Type;Actor User Type;Actor ID"
    )
    job = start_export(
        setup["admin"], filter_workspace_id=ws.id, csv_first_row_header=False
    )
    assert len(read_export(job).decode("utf-8-sig").strip().splitlines()) == 1


@pytest.mark.django_db
def test_csv_export_permissions_and_validation(setup, data_fixture, api_client):
    url = reverse("api:access_security_audit_log:export")
    admin_headers = auth(data_fixture, setup["admin"])

    response = api_client.post(url, {}, format="json", **admin_headers)
    assert response.status_code == HTTP_403_FORBIDDEN

    response = api_client.post(
        url,
        {"filter_workspace_id": 99999},
        format="json",
        **auth(data_fixture, setup["staff"]),
    )
    assert response.status_code == HTTP_404_NOT_FOUND

    for body in (
        {"filter_user_id": 1},
        {"filter_actor_id": 1},
        {"exclude_columns": "nope"},
        {"exclude_columns": "actor_id,user_id"},
        {"filter_action_type": "not_an_action"},
    ):
        response = api_client.post(
            url, body, format="json", **auth(data_fixture, setup["staff"])
        )
        assert response.status_code == HTTP_400_BAD_REQUEST, body
        assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"

    response = api_client.post(
        url,
        {"filter_workspace_id": setup["workspace"].id},
        format="json",
        **admin_headers,
    )
    assert response.status_code == HTTP_202_ACCEPTED
    assert response.json()["type"] == EXPORT_JOB_TYPE


def test_exclude_columns_normalization():
    assert normalize_exclude_columns("user_email, user_id") == "actor_name,actor_id"
    assert normalize_exclude_columns("") == ""
    with pytest.raises(Exception):
        normalize_exclude_columns(
            "workspace_name,workspace_id,type,description,timestamp,ip_address,"
            "actor_type,actor_user_type,actor_name,actor_id"
        )


@pytest.mark.django_db
def test_only_one_export_at_a_time(setup):
    from baserow.core.jobs.exceptions import MaxJobCountExceeded

    AuditLogExportJob.objects.create(user=setup["staff"], state="pending")
    with pytest.raises(MaxJobCountExceeded):
        JobHandler().create_and_start_job(setup["staff"], EXPORT_JOB_TYPE)


@pytest.mark.django_db
@override_settings(BASEROW_ENTERPRISE_AUDIT_LOG_RETENTION_DAYS=30)
def test_retention_cleanup_deletes_in_batches():
    now = datetime.now(tz=timezone.utc)
    for days in (100, 90, 40, 5, 1):
        create_entry(action_timestamp=now - timedelta(days=days))
    assert delete_old_entries(batch_size=2) == 3
    assert AuditLogEntry.objects.count() == 2


@pytest.mark.django_db
def test_list_audit_log_tool(setup):
    ws = setup["workspace"]
    now = datetime.now(tz=timezone.utc)
    for i in range(3):
        create_entry(
            workspace_id=ws.id,
            actor_id=5 + i,
            actor_name=f"Person {i}",
            action_timestamp=now - timedelta(hours=i),
        )
    create_entry(workspace_id=setup["other_workspace"].id)
    ctx = ToolContext(user=setup["admin"], workspace=ws, timezone="Europe/Amsterdam")

    result = list_audit_log(ctx, size=2)
    assert [e["actor"] for e in result["entries"]] == ["Person 0 (5)", "Person 1 (6)"]
    assert result["has_more"] is True
    assert result["entries"][0]["timestamp"].endswith(("+01:00", "+02:00"))
    assert list_audit_log(ctx, page=2, size=2)["has_more"] is False

    assert len(list_audit_log(ctx, user_id=6)["entries"]) == 1
    assert len(list_audit_log(ctx, query="person 2")["entries"]) == 1
    assert len(list_audit_log(ctx, action_types=["nothing"])["entries"]) == 0

    with pytest.raises(ToolInputError):
        list_audit_log(ctx, query="person", from_timestamp=now - timedelta(days=200))
    with pytest.raises(ToolInputError):
        list_audit_log(ctx, from_timestamp=now, to_timestamp=now - timedelta(days=1))

    member_ctx = ToolContext(user=setup["member"], workspace=ws)
    with pytest.raises(PermissionException):
        list_audit_log(member_ctx)


@pytest.mark.django_db
def test_admin_audit_log_tools(setup):
    ws = setup["workspace"]
    create_entry(workspace_id=ws.id, actor_id=5)
    create_entry(workspace_id=None, actor_id=6)
    staff_ctx = ToolContext(user=setup["staff"], workspace=None)

    result = admin_list_audit_log(staff_ctx)
    assert result["count"] == 2
    assert admin_list_audit_log(staff_ctx, workspace_id=ws.id)["count"] == 1
    with pytest.raises(ToolInputError):
        admin_list_audit_log(staff_ctx, actor_id=5)

    started = admin_export_audit_log(staff_ctx, workspace_id=ws.id)
    assert started["job_id"]

    plain_ctx = ToolContext(user=setup["admin"], workspace=None)
    from baserow.core.exceptions import IsNotAdminError

    with pytest.raises(IsNotAdminError):
        admin_list_audit_log(plain_ctx)
    with pytest.raises(IsNotAdminError):
        admin_get_audit_log_export(plain_ctx, job_id=started["job_id"])

    status = admin_get_audit_log_export(staff_ctx, job_id=started["job_id"])
    assert status["job_id"] == started["job_id"]


@pytest.mark.django_db
def test_mcp_tools_are_registered_with_their_scope():
    from baserow.core.mcp.registries import mcp_tool_registry

    assert mcp_tool_registry.get("list_audit_log").off_by_default is True
    assert mcp_tool_registry.get("list_audit_log").scope == "workspace"
    for name in (
        "admin_list_audit_log",
        "admin_export_audit_log",
        "admin_get_audit_log_export",
    ):
        assert mcp_tool_registry.get(name).scope == "admin"
