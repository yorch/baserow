from datetime import datetime, time, timezone
from unittest.mock import patch

from django.test.utils import override_settings
from django.urls import reverse

import pytest
import responses
from freezegun import freeze_time
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
)

from baserow.contrib.data_sync_types.constants import (
    DATA_SYNC_INTERVAL_DAILY,
    DATA_SYNC_INTERVAL_HOURLY,
    DATA_SYNC_INTERVAL_MANUAL,
    DEACTIVATION_REASON_FAILURE,
)
from baserow.contrib.data_sync_types.handler import EnterpriseDataSyncHandler
from baserow.contrib.data_sync_types.models import PeriodicDataSyncInterval
from baserow.contrib.data_sync_types.notification_types import (
    PeriodicDataSyncDeactivatedNotificationType,
)
from baserow.contrib.data_sync_types.tasks import (
    call_periodic_data_sync_syncs_that_are_due,
    sync_periodic_data_sync,
)
from baserow.contrib.database.data_sync.handler import DataSyncHandler
from baserow.contrib.database.data_sync.models import (
    DATA_SYNC_JOB_TRIGGERED_BY_PERIODIC,
    SyncDataSyncTableJob,
)
from baserow.core.action.signals import action_done
from baserow.core.jobs.exceptions import MaxJobCountExceeded
from baserow.core.notifications.models import Notification

GITHUB_URL = "https://api.github.com/repos/o/r/issues"


def _create_data_sync(data_fixture, user=None):
    user = user or data_fixture.create_user()
    database = data_fixture.create_database_application(user=user)
    data_sync = DataSyncHandler().create_data_sync_table(
        user=user,
        database=database,
        table_name="GitHub",
        type_name="github_issues",
        synced_properties=["id", "title"],
        github_issues_owner="o",
        github_issues_repo="r",
        github_issues_api_token="t",
    )
    return user, data_sync


def _create_interval(data_sync, user, **kwargs):
    values = {
        "interval": DATA_SYNC_INTERVAL_DAILY,
        "when": time(10, 0, 0),
        "authorized_user": user,
    }
    values.update(kwargs)
    return PeriodicDataSyncInterval.objects.create(data_sync=data_sync, **values)


@pytest.mark.django_db
def test_get_periodic_interval_defaults_to_manual(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    _, data_sync = _create_data_sync(data_fixture, user)
    url = reverse(
        "api:data_sync_types:periodic_interval", kwargs={"data_sync_id": data_sync.id}
    )
    response = api_client.get(url, HTTP_AUTHORIZATION=f"JWT {token}")
    assert response.status_code == HTTP_200_OK
    assert response.json() == {
        "interval": "MANUAL",
        "when": None,
        "automatically_deactivated": False,
    }


@pytest.mark.django_db
def test_update_periodic_interval(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    _, data_sync = _create_data_sync(data_fixture, user)
    url = reverse(
        "api:data_sync_types:periodic_interval", kwargs={"data_sync_id": data_sync.id}
    )
    recorded = []

    def receiver(sender, user, action_type, action_params, **kwargs):
        recorded.append((action_type, action_params))

    action_done.connect(receiver)
    try:
        response = api_client.patch(
            url,
            {"interval": "DAILY", "when": "10:30:15"},
            format="json",
            HTTP_AUTHORIZATION=f"JWT {token}",
        )
    finally:
        action_done.disconnect(receiver)
    assert response.status_code == HTTP_200_OK
    assert response.json() == {
        "interval": "DAILY",
        "when": "10:30:15",
        "automatically_deactivated": False,
    }
    periodic = PeriodicDataSyncInterval.objects.get(data_sync=data_sync)
    assert periodic.authorized_user_id == user.id
    assert periodic.when == time(10, 30, 15)

    # The action is recorded for the history.
    assert len(recorded) == 1
    assert recorded[0][0].type == "update_periodic_data_sync_interval"
    assert recorded[0][1]["data_sync_id"] == data_sync.id
    assert recorded[0][1]["interval"] == "DAILY"
    assert recorded[0][1]["when"] == "10:30:15"

    response = api_client.get(url, HTTP_AUTHORIZATION=f"JWT {token}")
    assert response.json()["interval"] == "DAILY"

    # Manual doesn't need a time, `automatically_deactivated` is read-only.
    response = api_client.patch(
        url,
        {"interval": "MANUAL", "automatically_deactivated": True},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK
    assert response.json() == {
        "interval": "MANUAL",
        "when": "00:00:00",
        "automatically_deactivated": False,
    }

    response = api_client.patch(
        url,
        {"interval": "WEEKLY", "when": "10:30:15"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"


@pytest.mark.django_db
def test_update_periodic_interval_reactivates_and_changes_user(
    api_client, data_fixture
):
    user, data_sync = _create_data_sync(data_fixture)
    other_user, other_token = data_fixture.create_user_and_token()
    workspace = data_sync.table.database.workspace
    data_fixture.create_user_workspace(
        workspace=workspace, user=other_user, permissions="ADMIN"
    )
    _create_interval(
        data_sync,
        user,
        automatically_deactivated=True,
        deactivation_reason=DEACTIVATION_REASON_FAILURE,
        consecutive_failed_count=4,
    )
    url = reverse(
        "api:data_sync_types:periodic_interval", kwargs={"data_sync_id": data_sync.id}
    )
    response = api_client.patch(
        url,
        {"interval": "HOURLY", "when": "00:15:00"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {other_token}",
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["automatically_deactivated"] is False
    periodic = PeriodicDataSyncInterval.objects.get(data_sync=data_sync)
    assert periodic.authorized_user_id == other_user.id
    assert periodic.automatically_deactivated is False
    assert periodic.deactivation_reason is None
    assert periodic.consecutive_failed_count == 0


@pytest.mark.django_db
def test_periodic_interval_permissions_and_not_found(api_client, data_fixture):
    user, data_sync = _create_data_sync(data_fixture)
    outsider, outsider_token = data_fixture.create_user_and_token()
    url = reverse(
        "api:data_sync_types:periodic_interval", kwargs={"data_sync_id": data_sync.id}
    )
    response = api_client.get(url, HTTP_AUTHORIZATION=f"JWT {outsider_token}")
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"
    response = api_client.patch(
        url,
        {"interval": "DAILY", "when": "10:00:00"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {outsider_token}",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"

    missing = reverse(
        "api:data_sync_types:periodic_interval", kwargs={"data_sync_id": 99999}
    )
    response = api_client.get(missing, HTTP_AUTHORIZATION=f"JWT {outsider_token}")
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_DATA_SYNC_DOES_NOT_EXIST"

    # Not authenticated
    assert api_client.get(url).status_code == 401


def _due_ids(django_capture_on_commit_callbacks, now):
    with patch(
        "baserow.contrib.data_sync_types.tasks.sync_periodic_data_sync.delay"
    ) as delay:
        with freeze_time(now):
            with django_capture_on_commit_callbacks(execute=True):
                call_periodic_data_sync_syncs_that_are_due()
    return sorted(c.args[0] for c in delay.call_args_list)


@pytest.mark.django_db
def test_due_selection(data_fixture, django_capture_on_commit_callbacks):
    user = data_fixture.create_user()
    intervals = {}
    for name, kwargs in {
        "daily_due": {"interval": "DAILY", "when": time(9, 0, 0)},
        "daily_later": {"interval": "DAILY", "when": time(13, 0, 0)},
        "daily_already": {
            "interval": "DAILY",
            "when": time(9, 0, 0),
            "last_periodic_sync": datetime(2024, 5, 1, 0, 30, tzinfo=timezone.utc),
        },
        "daily_yesterday": {
            "interval": "DAILY",
            "when": time(9, 0, 0),
            "last_periodic_sync": datetime(2024, 4, 30, 23, 59, tzinfo=timezone.utc),
        },
        "hourly_due": {"interval": "HOURLY", "when": time(0, 10, 0)},
        "hourly_not_yet": {"interval": "HOURLY", "when": time(0, 40, 0)},
        "hourly_edge_second": {"interval": "HOURLY", "when": time(0, 30, 30)},
        "hourly_already": {
            "interval": "HOURLY",
            "when": time(0, 10, 0),
            "last_periodic_sync": datetime(2024, 5, 1, 12, 5, tzinfo=timezone.utc),
        },
        "manual": {"interval": "MANUAL", "when": time(0, 0, 0)},
        "deactivated": {
            "interval": "HOURLY",
            "when": time(0, 0, 0),
            "automatically_deactivated": True,
        },
    }.items():
        _, data_sync = _create_data_sync(data_fixture, user)
        intervals[name] = _create_interval(data_sync, user, **kwargs)

    # 12:30:10 UTC
    now = datetime(2024, 5, 1, 12, 30, 10, tzinfo=timezone.utc)
    due = _due_ids(django_capture_on_commit_callbacks, now)
    expected = sorted(
        intervals[n].id for n in ("daily_due", "daily_yesterday", "hourly_due")
    )
    assert due == expected

    # `last_periodic_sync` is set before dispatching, so it's not due again.
    for name in ("daily_due", "daily_yesterday", "hourly_due"):
        intervals[name].refresh_from_db()
        assert intervals[name].last_periodic_sync == now
    assert _due_ids(django_capture_on_commit_callbacks, now) == []

    # The next hour the hourly one is due again.
    later = datetime(2024, 5, 1, 13, 30, 10, tzinfo=timezone.utc)
    due = _due_ids(django_capture_on_commit_callbacks, later)
    assert intervals["hourly_due"].id in due
    assert intervals["daily_later"].id in due
    assert intervals["hourly_not_yet"].id not in due
    assert intervals["daily_due"].id not in due


@pytest.mark.django_db
@responses.activate
def test_sync_periodic_data_sync_success_creates_periodic_job(data_fixture):
    responses.add(responses.GET, GITHUB_URL, json=[])
    user, data_sync = _create_data_sync(data_fixture)
    periodic = _create_interval(data_sync, user, consecutive_failed_count=2)

    assert sync_periodic_data_sync(periodic.id) is True
    job = SyncDataSyncTableJob.objects.get()
    assert job.triggered_by == DATA_SYNC_JOB_TRIGGERED_BY_PERIODIC
    assert job.user_id == user.id
    assert job.data_sync_id == data_sync.id
    periodic.refresh_from_db()
    assert periodic.consecutive_failed_count == 0
    assert periodic.automatically_deactivated is False


@pytest.mark.django_db
@responses.activate
@override_settings(BASEROW_ENTERPRISE_MAX_PERIODIC_DATA_SYNC_CONSECUTIVE_ERRORS=2)
def test_sync_periodic_data_sync_failures_deactivate_and_notify(
    data_fixture, django_capture_on_commit_callbacks
):
    responses.add(responses.GET, GITHUB_URL, status=500, body="error")
    user, data_sync = _create_data_sync(data_fixture)
    periodic = _create_interval(data_sync, user)

    with django_capture_on_commit_callbacks(execute=True):
        assert sync_periodic_data_sync(periodic.id) is False
    periodic.refresh_from_db()
    assert periodic.consecutive_failed_count == 1
    assert periodic.automatically_deactivated is False
    assert Notification.objects.count() == 0

    with django_capture_on_commit_callbacks(execute=True):
        assert sync_periodic_data_sync(periodic.id) is False
    periodic.refresh_from_db()
    assert periodic.consecutive_failed_count == 2
    assert periodic.automatically_deactivated is True
    assert periodic.deactivation_reason == DEACTIVATION_REASON_FAILURE

    notification = Notification.objects.get()
    assert notification.type == PeriodicDataSyncDeactivatedNotificationType.type
    assert notification.data == {
        "data_sync_id": data_sync.id,
        "table_name": data_sync.table.name,
        "table_id": data_sync.table_id,
        "database_id": data_sync.table.database_id,
        "deactivation_reason": DEACTIVATION_REASON_FAILURE,
    }
    assert [r.id for r in notification.recipients.all()] == [user.id]

    # A deactivated sync is skipped.
    assert sync_periodic_data_sync(periodic.id) is False
    assert SyncDataSyncTableJob.objects.count() == 2


@pytest.mark.django_db
def test_sync_periodic_data_sync_edge_cases(data_fixture):
    user, data_sync = _create_data_sync(data_fixture)

    # Without an authorized user the job can't be created, which is a failure.
    periodic = _create_interval(data_sync, None)
    assert sync_periodic_data_sync(periodic.id) is False
    periodic.refresh_from_db()
    assert periodic.consecutive_failed_count == 1

    # Manual and unknown intervals are skipped.
    periodic.interval = DATA_SYNC_INTERVAL_MANUAL
    periodic.save()
    assert sync_periodic_data_sync(periodic.id) is False
    assert sync_periodic_data_sync(99999) is False

    # A job that can't be scheduled is skipped without counting as a failure.
    periodic.interval = DATA_SYNC_INTERVAL_HOURLY
    periodic.authorized_user = user
    periodic.consecutive_failed_count = 0
    periodic.save()
    with patch(
        "baserow.contrib.data_sync_types.handler.JobHandler.create_and_start_job",
        side_effect=MaxJobCountExceeded("running"),
    ):
        assert sync_periodic_data_sync(periodic.id) is False
    periodic.refresh_from_db()
    assert periodic.consecutive_failed_count == 0


@pytest.mark.django_db
@responses.activate
def test_already_running_job_is_not_a_failure(data_fixture):
    responses.add(responses.GET, GITHUB_URL, json=[])
    user, data_sync = _create_data_sync(data_fixture)
    periodic = _create_interval(data_sync, user)
    handler = DataSyncHandler()
    with patch.object(
        DataSyncHandler,
        "sync_data_sync_table",
        side_effect=__import__(
            "baserow.contrib.database.data_sync.exceptions",
            fromlist=["SyncDataSyncTableAlreadyRunning"],
        ).SyncDataSyncTableAlreadyRunning("running"),
    ):
        assert sync_periodic_data_sync(periodic.id) is False
    periodic.refresh_from_db()
    assert periodic.consecutive_failed_count == 0
    assert handler is not None


def test_settings_defaults(settings):
    assert settings.BASEROW_ENTERPRISE_PERIODIC_DATA_SYNC_CHECK_INTERVAL_MINUTES == 1
    assert settings.BASEROW_ENTERPRISE_MAX_PERIODIC_DATA_SYNC_CONSECUTIVE_ERRORS == 4
    assert EnterpriseDataSyncHandler is not None
    assert DATA_SYNC_INTERVAL_DAILY == "DAILY"
