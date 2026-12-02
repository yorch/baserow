from unittest.mock import MagicMock, patch

from django.conf import settings
from django.test.utils import override_settings

import pytest
from celery.exceptions import Retry

from baserow.contrib.data_sync_types.notification_types import (
    TwoWaySyncDeactivatedNotificationType,
    TwoWaySyncUpdateFailedNotificationType,
)
from baserow.contrib.data_sync_types.postgresql import TwoWayPostgreSQLDataSyncType
from baserow.contrib.data_sync_types.strategies import RealtimePushTwoWaySyncStrategy
from baserow.contrib.database.data_sync.exceptions import SyncError
from baserow.contrib.database.data_sync.handler import DataSyncHandler
from baserow.contrib.database.data_sync.models import DataSync, DataSyncSyncedProperty
from baserow.contrib.database.data_sync.registries import (
    two_way_sync_strategy_type_registry,
)
from baserow.core.notifications.models import Notification


def _task(retries=0):
    task = MagicMock()
    task.request.retries = retries
    task.retry.side_effect = Retry()
    return task


@pytest.fixture
def two_way_data_sync(data_fixture, create_postgresql_test_table):
    default_database = settings.DATABASES["default"]
    user = data_fixture.create_user()
    admin = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    data_fixture.create_user_workspace(
        workspace=workspace, user=admin, permissions="ADMIN"
    )
    member = data_fixture.create_user()
    data_fixture.create_user_workspace(
        workspace=workspace, user=member, permissions="MEMBER"
    )
    database = data_fixture.create_database_application(user=user, workspace=workspace)
    handler = DataSyncHandler()
    data_sync = handler.create_data_sync_table(
        user=user,
        database=database,
        table_name="Test",
        type_name="postgresql",
        synced_properties=["id", "text_col"],
        two_way_sync=True,
        postgresql_host=default_database["HOST"],
        postgresql_username=default_database["USER"],
        postgresql_password=default_database["PASSWORD"],
        postgresql_port=default_database["PORT"],
        postgresql_database=default_database["NAME"],
        postgresql_table=create_postgresql_test_table,
        postgresql_sslmode=default_database["OPTIONS"].get("sslmode", "prefer"),
    )
    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    return data_sync, user, admin, member


def test_strategy_registered():
    strategy = two_way_sync_strategy_type_registry.get("realtime_push")
    assert isinstance(strategy, RealtimePushTwoWaySyncStrategy)
    # No arguments are needed to enable it.
    strategy.before_enable()
    strategy.before_enable(object())


@pytest.mark.django_db(transaction=True)
@override_settings(BASEROW_TWO_WAY_SYNC_MAX_RETRIES=3)
def test_failure_is_retried_with_exponential_backoff(two_way_data_sync):
    data_sync, *_ = two_way_data_sync
    strategy = RealtimePushTwoWaySyncStrategy()
    with patch.object(
        TwoWayPostgreSQLDataSyncType, "delete_rows", side_effect=SyncError("fail")
    ):
        for retries in range(3):
            task = _task(retries)
            with pytest.raises(Retry):
                strategy.rows_deleted(task, [{"id": 1}], data_sync)
            task.retry.assert_called_once()
            assert task.retry.call_args.kwargs["countdown"] == 2**retries
            assert task.retry.call_args.kwargs["max_retries"] == 3

    data_sync.refresh_from_db()
    assert data_sync.two_way_sync_consecutive_failures == 0
    assert Notification.objects.count() == 0


@pytest.mark.django_db(transaction=True)
@override_settings(
    BASEROW_TWO_WAY_SYNC_MAX_RETRIES=1, BASEROW_TWO_WAY_SYNC_MAX_CONSECUTIVE_FAILURES=2
)
def test_failures_notify_admins_and_deactivate(two_way_data_sync):
    data_sync, user, admin, member = two_way_data_sync
    strategy = RealtimePushTwoWaySyncStrategy()
    table = data_sync.table
    assert table.field_set.filter(read_only=False).exists()

    with patch.object(
        TwoWayPostgreSQLDataSyncType,
        "update_rows",
        side_effect=SyncError("The database is down"),
    ):
        strategy.rows_updated(_task(1), [{"id": 1}], data_sync, [1])
        data_sync.refresh_from_db()
        assert data_sync.two_way_sync_consecutive_failures == 1
        assert data_sync.two_way_sync is True
        notifications = Notification.objects.filter(
            type=TwoWaySyncUpdateFailedNotificationType.type
        )
        # Only the workspace admins are notified.
        recipients = {r.id for n in notifications for r in n.recipients.all()}
        assert recipients == {user.id, admin.id}
        assert notifications.first().data["error"] == "The database is down"
        assert notifications.first().data["table_id"] == table.id

        strategy.rows_updated(_task(1), [{"id": 1}], data_sync, [1])

    data_sync.refresh_from_db()
    assert data_sync.two_way_sync is False
    assert data_sync.two_way_sync_consecutive_failures == 2
    assert not table.field_set.filter(read_only=False).exists()
    assert Notification.objects.filter(
        type=TwoWaySyncDeactivatedNotificationType.type
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_success_resets_failures(two_way_data_sync):
    data_sync, *_ = two_way_data_sync
    DataSync.objects.filter(id=data_sync.id).update(two_way_sync_consecutive_failures=5)
    data_sync.refresh_from_db()
    with patch.object(TwoWayPostgreSQLDataSyncType, "delete_rows") as delete_rows:
        RealtimePushTwoWaySyncStrategy().rows_deleted(_task(), [], data_sync)
    delete_rows.assert_called_once()
    data_sync.refresh_from_db()
    assert data_sync.two_way_sync_consecutive_failures == 0


@pytest.mark.django_db(transaction=True)
def test_created_rows_write_back_generated_primary(two_way_data_sync):
    data_sync, user, *_ = two_way_data_sync
    ids = {
        p.key: p.field_id
        for p in DataSyncSyncedProperty.objects.filter(data_sync=data_sync)
    }
    table = data_sync.table
    row = table.get_model().objects.create(**{f"field_{ids['text_col']}": "x"})

    result = [
        {"id": row.id, f"field_{ids['id']}": 12345},
        {"id": 999},  # only the id, dropped
        {},
        None,
    ]
    with (
        patch.object(TwoWayPostgreSQLDataSyncType, "create_rows", return_value=result),
        patch(
            "baserow.contrib.data_sync_types.strategies.RowHandler.force_update_rows"
        ) as force_update,
    ):
        RealtimePushTwoWaySyncStrategy().rows_created(
            _task(), [{"id": row.id}], data_sync
        )

    force_update.assert_called_once()
    kwargs = force_update.call_args.kwargs
    assert kwargs["rows_values"] == [{"id": row.id, f"field_{ids['id']}": 12345}]
    assert kwargs["signal_params"] == {"skip_two_way_sync": True}
    assert kwargs["user"] is None
