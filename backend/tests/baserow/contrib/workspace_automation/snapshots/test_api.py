from django.shortcuts import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_404_NOT_FOUND,
)

from baserow.contrib.workspace_automation.models import (
    AutomaticSnapshotLastRun,
    AutomaticSnapshotSchedule,
)
from baserow.core.action.handler import ActionHandler
from baserow.core.action.registries import action_type_registry
from baserow.core.action.scopes import WorkspaceActionScopeType


def auth(data_fixture, user):
    return {"HTTP_AUTHORIZATION": f"JWT {data_fixture.generate_token(user)}"}


def app_url(application_id):
    return reverse(
        "api:workspace_automation_snapshots:application",
        kwargs={"application_id": application_id},
    )


def ws_url(workspace_id):
    return reverse(
        "api:workspace_automation_snapshots:workspace",
        kwargs={"workspace_id": workspace_id},
    )


def bulk_url(workspace_id):
    return reverse(
        "api:workspace_automation_snapshots:workspace_bulk",
        kwargs={"workspace_id": workspace_id},
    )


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
def test_application_schedule_crud(api_client, data_fixture, setup):
    admin, _, workspace, application = setup
    headers = auth(data_fixture, admin)

    response = api_client.get(app_url(application.id), **headers)
    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["state"] == "workspace_default"
    assert body["schedule"] is None and body["last_run"] is None
    assert body["min_interval_minutes"] == 60

    response = api_client.post(
        app_url(application.id),
        {"interval": "DAY", "hour": 3},
        **headers,
        format="json",
    )
    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["application_id"] == application.id
    assert body["hour"] == 3 and body["enabled"] is True
    assert body["next_run_at"] is not None and body["paused_reason"] is None

    response = api_client.post(
        app_url(application.id), {"interval": "DAY"}, **headers, format="json"
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert (
        response.json()["error"] == "ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_ALREADY_EXISTS"
    )

    response = api_client.patch(
        app_url(application.id), {"enabled": False}, **headers, format="json"
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["enabled"] is False
    assert api_client.get(app_url(application.id), **headers).json()["state"] == "off"

    response = api_client.delete(app_url(application.id), **headers)
    assert response.status_code == HTTP_204_NO_CONTENT
    response = api_client.delete(app_url(application.id), **headers)
    assert response.status_code == HTTP_404_NOT_FOUND
    assert (
        response.json()["error"] == "ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_DOES_NOT_EXIST"
    )


@pytest.mark.django_db
def test_application_schedule_overview_reports_last_run_and_default(
    api_client, data_fixture, setup
):
    admin, _, workspace, application = setup
    default = AutomaticSnapshotSchedule.objects.create(
        workspace=workspace, interval="DAY"
    )
    AutomaticSnapshotLastRun.objects.create(
        application=application,
        schedule=default,
        finished_at="2026-01-01T00:00:00Z",
        error="boom",
    )
    body = api_client.get(app_url(application.id), **auth(data_fixture, admin)).json()
    assert body["state"] == "workspace_default"
    assert body["workspace_default"]["id"] == default.id
    assert body["workspace_default"]["application_id"] is None
    assert body["last_run"]["error"] == "boom"


@pytest.mark.django_db
def test_validation_errors(api_client, data_fixture, setup):
    admin, _, workspace, application = setup
    headers = auth(data_fixture, admin)
    response = api_client.post(app_url(application.id), {}, **headers, format="json")
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"

    response = api_client.post(
        app_url(application.id),
        {"interval": "DAY", "hour": 30},
        **headers,
        format="json",
    )
    assert response.json()["error"] == "ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_INVALID"
    assert response.json()["detail"] == "The hour must be between 0-23."

    response = api_client.post(
        app_url(application.id),
        {"interval": "MINUTE", "minute": 5},
        **headers,
        format="json",
    )
    assert (
        response.json()["error"]
        == "ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_INTERVAL_TOO_SHORT"
    )
    assert response.json()["detail"] == (
        "Automatic snapshots can't run more often than every 60 minutes."
    )


@pytest.mark.django_db
def test_permissions(api_client, data_fixture, setup):
    admin, member, workspace, application = setup
    outsider = data_fixture.create_user()

    member_headers = auth(data_fixture, member)
    assert (
        api_client.get(app_url(application.id), **member_headers).status_code
        == HTTP_401_UNAUTHORIZED
    )
    assert (
        api_client.post(
            ws_url(workspace.id), {"interval": "DAY"}, **member_headers, format="json"
        ).status_code
        == HTTP_401_UNAUTHORIZED
    )
    assert (
        api_client.get(ws_url(workspace.id), **member_headers).status_code
        == HTTP_401_UNAUTHORIZED
    )
    response = api_client.get(app_url(application.id), **auth(data_fixture, outsider))
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"
    response = api_client.get(app_url(99999), **auth(data_fixture, admin))
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_APPLICATION_DOES_NOT_EXIST"
    response = api_client.get(ws_url(99999), **auth(data_fixture, admin))
    assert response.json()["error"] == "ERROR_GROUP_DOES_NOT_EXIST"


@pytest.mark.django_db
def test_workspace_schedule_crud(api_client, data_fixture, setup):
    admin, _, workspace, application = setup
    headers = auth(data_fixture, admin)

    body = api_client.get(ws_url(workspace.id), **headers).json()
    assert body == {
        "workspace_default": None,
        "application_schedules": [],
        "min_interval_minutes": 60,
    }

    response = api_client.patch(
        ws_url(workspace.id), {"hour": 2}, **headers, format="json"
    )
    assert (
        response.json()["error"] == "ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_DOES_NOT_EXIST"
    )

    response = api_client.post(
        ws_url(workspace.id), {"interval": "WEEK"}, **headers, format="json"
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["application_id"] is None
    assert api_client.post(
        ws_url(workspace.id), {"interval": "WEEK"}, **headers, format="json"
    ).json()["error"] == ("ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_ALREADY_EXISTS")

    api_client.post(
        app_url(application.id), {"interval": "DAY"}, **headers, format="json"
    )
    body = api_client.get(ws_url(workspace.id), **headers).json()
    assert body["workspace_default"]["interval"] == "WEEK"
    assert [s["application_id"] for s in body["application_schedules"]] == [
        application.id
    ]

    response = api_client.patch(
        ws_url(workspace.id), {"enabled": False}, **headers, format="json"
    )
    assert response.json()["enabled"] is False
    assert (
        api_client.delete(ws_url(workspace.id), **headers).status_code
        == HTTP_204_NO_CONTENT
    )
    assert AutomaticSnapshotSchedule.objects.filter(application=None).count() == 0


@pytest.mark.django_db
def test_bulk_apply_and_reset(api_client, data_fixture, setup):
    admin, _, workspace, application = setup
    other = data_fixture.create_database_application(user=admin, workspace=workspace)
    headers = auth(data_fixture, admin)
    api_client.post(
        app_url(other.id), {"interval": "HOUR", "minute": 7}, **headers, format="json"
    )

    response = api_client.post(
        bulk_url(workspace.id),
        {"application_ids": [application.id, other.id], "action": "apply"},
        **headers,
        format="json",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"
    assert "schedule" in response.json()["detail"]

    response = api_client.post(
        bulk_url(workspace.id),
        {
            "application_ids": [application.id, other.id],
            "action": "apply",
            "schedule": {"interval": "DAY", "hour": 5},
        },
        **headers,
        format="json",
    )
    assert response.status_code == HTTP_204_NO_CONTENT
    schedules = AutomaticSnapshotSchedule.objects.filter(application__isnull=False)
    assert {(s.application_id, s.interval, s.hour, s.minute) for s in schedules} == {
        (application.id, "DAY", 5, 0),
        (other.id, "DAY", 5, 0),
    }

    response = api_client.post(
        bulk_url(workspace.id),
        {"application_ids": [other.id], "action": "reset"},
        **headers,
        format="json",
    )
    assert response.status_code == HTTP_204_NO_CONTENT
    assert [s.application_id for s in AutomaticSnapshotSchedule.objects.all()] == [
        application.id
    ]


@pytest.mark.django_db
def test_bulk_is_atomic_and_checks_every_application(api_client, data_fixture, setup):
    admin, _, workspace, application = setup
    foreign = data_fixture.create_database_application()
    headers = auth(data_fixture, admin)
    response = api_client.post(
        bulk_url(workspace.id),
        {
            "application_ids": [application.id, foreign.id],
            "action": "apply",
            "schedule": {"interval": "DAY"},
        },
        **headers,
        format="json",
    )
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_APPLICATION_DOES_NOT_EXIST"
    assert AutomaticSnapshotSchedule.objects.count() == 0

    # A failure half way through rolls everything back.
    response = api_client.post(
        bulk_url(workspace.id),
        {
            "application_ids": [application.id],
            "action": "apply",
            "schedule": {"interval": "MINUTE", "minute": 2},
        },
        **headers,
        format="json",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert AutomaticSnapshotSchedule.objects.count() == 0


@pytest.mark.django_db
def test_workspace_listing_hides_invisible_applications(
    api_client, data_fixture, setup
):
    admin, _, workspace, application = setup
    other_workspace_app = data_fixture.create_database_application()
    AutomaticSnapshotSchedule.objects.create(
        workspace=workspace, application=application, interval="DAY"
    )
    AutomaticSnapshotSchedule.objects.create(
        workspace=other_workspace_app.workspace,
        application=other_workspace_app,
        interval="DAY",
    )
    body = api_client.get(ws_url(workspace.id), **auth(data_fixture, admin)).json()
    assert len(body["application_schedules"]) == 1


@pytest.mark.django_db
def test_actions_undo_redo(data_fixture, setup):
    from baserow.contrib.workspace_automation.snapshots.actions import (
        CreateApplicationAutomaticSnapshotScheduleActionType,
        DeleteApplicationAutomaticSnapshotScheduleActionType,
        UpdateApplicationAutomaticSnapshotScheduleActionType,
    )

    admin, _, workspace, application = setup
    scope = [WorkspaceActionScopeType.value(workspace.id)]
    session = "session"
    admin.session_id = session  # not used by the handler directly

    from baserow.api.sessions import set_untrusted_client_session_id

    set_untrusted_client_session_id(admin, session)

    create = action_type_registry.get_by_type(
        CreateApplicationAutomaticSnapshotScheduleActionType
    )
    update = action_type_registry.get_by_type(
        UpdateApplicationAutomaticSnapshotScheduleActionType
    )
    delete = action_type_registry.get_by_type(
        DeleteApplicationAutomaticSnapshotScheduleActionType
    )

    create.do(admin, application, {"interval": "DAY", "hour": 4})
    assert AutomaticSnapshotSchedule.objects.get().hour == 4
    ActionHandler.undo(admin, scope, session)
    assert AutomaticSnapshotSchedule.objects.count() == 0
    ActionHandler.redo(admin, scope, session)
    assert AutomaticSnapshotSchedule.objects.get().hour == 4

    update.do(admin, application, {"hour": 9})
    assert AutomaticSnapshotSchedule.objects.get().hour == 9
    ActionHandler.undo(admin, scope, session)
    assert AutomaticSnapshotSchedule.objects.get().hour == 4
    ActionHandler.redo(admin, scope, session)
    assert AutomaticSnapshotSchedule.objects.get().hour == 9

    delete.do(admin, application)
    assert AutomaticSnapshotSchedule.objects.count() == 0
    ActionHandler.undo(admin, scope, session)
    restored = AutomaticSnapshotSchedule.objects.get()
    assert restored.hour == 9 and restored.application_id == application.id
    ActionHandler.redo(admin, scope, session)
    assert AutomaticSnapshotSchedule.objects.count() == 0


@pytest.mark.django_db
def test_admin_only_operations_registered():
    from baserow.core.permission_manager import BasicPermissionManagerType

    for operation in [
        "workspace.read_automatic_snapshot_schedule",
        "workspace.update_automatic_snapshot_schedule",
        "application.read_automatic_snapshot_schedule",
        "application.update_automatic_snapshot_schedule",
    ]:
        assert operation in BasicPermissionManagerType.ADMIN_ONLY_OPERATIONS
