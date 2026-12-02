from datetime import datetime, timezone

from django.test.utils import override_settings

import pytest
from freezegun import freeze_time

from baserow.contrib.workspace_automation.models import (
    AutomaticSnapshotLastRun,
    AutomaticSnapshotSchedule,
)
from baserow.contrib.workspace_automation.snapshots.exceptions import (
    AutomaticSnapshotScheduleAlreadyExists,
    AutomaticSnapshotScheduleIntervalTooShort,
    AutomaticSnapshotScheduleInvalid,
)
from baserow.contrib.workspace_automation.snapshots.handler import (
    AutomaticSnapshotScheduleHandler,
)
from baserow.core.models import Snapshot

MIN = "BASEROW_ENTERPRISE_AUTOMATIC_SNAPSHOTS_MIN_INTERVAL_MINUTES"


@pytest.fixture
def handler():
    return AutomaticSnapshotScheduleHandler()


@pytest.mark.django_db
def test_create_validates_ranges(data_fixture, handler):
    workspace = data_fixture.create_workspace()
    for values in [
        {"interval": "DAY", "timezone": "Nope/Nope"},
        {"interval": "DAY", "hour": 24},
        {"interval": "WEEK", "day_of_week": 7},
        {"interval": "MONTH", "day_of_month": 0},
        {"interval": "DAY", "minute": 60},
        {"interval": "MINUTE", "minute": 0},
    ]:
        with pytest.raises(AutomaticSnapshotScheduleInvalid):
            handler.create_schedule(workspace, **values)
    assert AutomaticSnapshotSchedule.objects.count() == 0


@pytest.mark.django_db
@override_settings(**{MIN: 60})
def test_create_enforces_min_interval(data_fixture, handler):
    workspace = data_fixture.create_workspace()
    with pytest.raises(AutomaticSnapshotScheduleIntervalTooShort) as exc:
        handler.create_schedule(workspace, interval="MINUTE", minute=30)
    assert str(exc.value) == (
        "Automatic snapshots can't run more often than every 60 minutes."
    )
    schedule = handler.create_schedule(workspace, interval="HOUR")
    assert schedule.next_run_at is not None


@pytest.mark.django_db
@override_settings(**{MIN: 60})
def test_update_only_checks_min_when_interval_changes(data_fixture, handler):
    workspace = data_fixture.create_workspace()
    with override_settings(**{MIN: 1}):
        schedule = handler.create_schedule(workspace, interval="MINUTE", minute=5)
    # Turning it off is still possible after the minimum was raised.
    handler.update_schedule(schedule, enabled=False)
    with pytest.raises(AutomaticSnapshotScheduleIntervalTooShort):
        handler.update_schedule(schedule, minute=10)


@pytest.mark.django_db
def test_unique_schedules(data_fixture, handler):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    application = data_fixture.create_database_application(
        user=user, workspace=workspace
    )
    handler.create_schedule(workspace, interval="DAY")
    with pytest.raises(AutomaticSnapshotScheduleAlreadyExists):
        handler.create_schedule(workspace, interval="DAY")
    handler.create_schedule(workspace, application, interval="DAY")
    with pytest.raises(AutomaticSnapshotScheduleAlreadyExists):
        handler.create_schedule(workspace, application, interval="HOUR")


@pytest.mark.django_db
@freeze_time("2026-03-10 10:30:00")
def test_next_run_on_create_and_update(data_fixture, handler):
    workspace = data_fixture.create_workspace()
    schedule = handler.create_schedule(
        workspace, interval="DAY", hour=12, minute=15, timezone="UTC"
    )
    assert schedule.next_run_at == datetime(2026, 3, 10, 12, 15, tzinfo=timezone.utc)
    schedule = handler.update_schedule(schedule, hour=9)
    assert schedule.next_run_at == datetime(2026, 3, 11, 9, 15, tzinfo=timezone.utc)


@pytest.mark.django_db
def test_due_selection(data_fixture, handler):
    user = data_fixture.create_user()
    ws1 = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    ws2 = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    ws3 = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    with freeze_time("2026-03-10 10:00:00"):
        s1 = handler.create_schedule(ws1, interval="HOUR")
        s2 = handler.create_schedule(ws2, interval="HOUR")
        s3 = handler.create_schedule(ws3, interval="HOUR")
    handler.update_schedule(s2, enabled=False)
    ws3.trashed = True
    ws3.save()

    with freeze_time("2026-03-10 13:00:30"):
        due = handler.run_due_schedules()
    assert due == [s1.id]
    s1.refresh_from_db()
    # No catching up: one run, then the next occurrence after now.
    assert s1.next_run_at == datetime(2026, 3, 10, 14, 0, tzinfo=timezone.utc)
    s3.refresh_from_db()
    assert s3.next_run_at == datetime(2026, 3, 10, 11, 0, tzinfo=timezone.utc)


@pytest.mark.django_db
@override_settings(**{MIN: 120})
def test_due_schedule_is_clamped_to_min_interval(data_fixture, handler):
    workspace = data_fixture.create_workspace()
    schedule = AutomaticSnapshotSchedule.objects.create(
        workspace=workspace,
        interval="MINUTE",
        minute=5,
        next_run_at=datetime(2026, 3, 10, 9, 0, tzinfo=timezone.utc),
    )
    now = datetime(2026, 3, 10, 10, 0, 40, tzinfo=timezone.utc)
    assert handler.run_due_schedules(now) == [schedule.id]
    schedule.refresh_from_db()
    assert schedule.next_run_at == datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc)

    hourly = AutomaticSnapshotSchedule.objects.create(
        workspace=data_fixture.create_workspace(),
        interval="HOUR",
        minute=30,
        next_run_at=datetime(2026, 3, 10, 9, 0, tzinfo=timezone.utc),
    )
    assert handler.run_due_schedules(now) == [hourly.id]
    hourly.refresh_from_db()
    assert hourly.next_run_at == datetime(2026, 3, 10, 12, 30, tzinfo=timezone.utc)


@pytest.mark.django_db
def test_due_batch_cap(data_fixture, handler, monkeypatch):
    monkeypatch.setattr(
        "baserow.contrib.workspace_automation.snapshots.handler"
        ".DUE_SCHEDULES_BATCH_SIZE",
        2,
    )
    past = datetime(2026, 1, 1, tzinfo=timezone.utc)
    ids = [
        AutomaticSnapshotSchedule.objects.create(
            workspace=data_fixture.create_workspace(),
            interval="HOUR",
            next_run_at=past,
        ).id
        for _ in range(3)
    ]
    assert (
        handler.run_due_schedules(datetime(2026, 3, 1, tzinfo=timezone.utc)) == ids[:2]
    )


@pytest.mark.django_db
def test_covered_applications(data_fixture, handler):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    app_a = data_fixture.create_database_application(user=user, workspace=workspace)
    app_b = data_fixture.create_database_application(user=user, workspace=workspace)
    app_c = data_fixture.create_database_application(user=user, workspace=workspace)
    app_c.trashed = True
    app_c.save()
    default = handler.create_schedule(workspace, interval="DAY")
    own = handler.create_schedule(workspace, app_b, interval="DAY")
    handler.update_schedule(own, enabled=False)

    assert [a.id for a in handler.get_covered_applications(default)] == [app_a.id]
    assert [a.id for a in handler.get_covered_applications(own)] == [app_b.id]


@pytest.mark.django_db
def test_application_ids_skip_max_zero(data_fixture, handler):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    app_a = data_fixture.create_database_application(user=user, workspace=workspace)
    app_b = data_fixture.create_database_application(
        user=user, workspace=workspace, max_snapshots=0
    )
    schedule = handler.create_schedule(workspace, interval="DAY")
    assert handler.get_application_ids_to_snapshot(schedule.id) == [app_a.id]
    assert app_b.id not in handler.get_application_ids_to_snapshot(schedule.id)
    handler.update_schedule(schedule, enabled=False)
    assert handler.get_application_ids_to_snapshot(schedule.id) == []


@pytest.mark.django_db(transaction=True)
@freeze_time("2026-03-10 10:30:00")
def test_create_snapshot_success_and_unique_names(data_fixture, handler):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    application = data_fixture.create_database_application(
        user=user, workspace=workspace
    )
    schedule = handler.create_schedule(workspace, interval="DAY")

    handler.create_snapshot(schedule.id, application.id)
    handler.create_snapshot(schedule.id, application.id)

    snapshots = Snapshot.objects.filter(snapshot_from_application=application)
    names = sorted(s.name for s in snapshots)
    assert names == [
        "Automatic snapshot 2026-03-10 10:30",
        "Automatic snapshot 2026-03-10 10:30 (2)",
    ]
    assert all(s.created_automatically and not s.protected for s in snapshots)
    assert all(s.created_by is None for s in snapshots)
    last_run = AutomaticSnapshotLastRun.objects.get(application=application)
    assert last_run.error == ""
    assert last_run.schedule_id == schedule.id


@pytest.mark.django_db(transaction=True)
def test_create_snapshot_uses_schedule_timezone_in_name(data_fixture, handler):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    application = data_fixture.create_database_application(
        user=user, workspace=workspace
    )
    schedule = handler.create_schedule(
        workspace, interval="DAY", timezone="Europe/Amsterdam"
    )
    with freeze_time("2026-01-10 10:30:00"):
        handler.create_snapshot(schedule.id, application.id)
    assert Snapshot.objects.get().name == "Automatic snapshot 2026-01-10 11:30"


@pytest.mark.django_db
def test_create_snapshot_skips_when_not_covered(data_fixture, handler):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    application = data_fixture.create_database_application(
        user=user, workspace=workspace
    )
    default = handler.create_schedule(workspace, interval="DAY")
    # The application got its own schedule after the run was queued.
    handler.create_schedule(workspace, application, interval="DAY")
    handler.create_snapshot(default.id, application.id)
    assert Snapshot.objects.count() == 0
    assert AutomaticSnapshotLastRun.objects.count() == 0

    handler.delete_schedule(default)
    handler.create_snapshot(default.id, application.id)
    assert Snapshot.objects.count() == 0


@pytest.mark.django_db
def test_create_snapshot_silently_skips_max_zero_and_running(
    data_fixture, handler, monkeypatch
):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    zero = data_fixture.create_database_application(
        user=user, workspace=workspace, max_snapshots=0
    )
    other = data_fixture.create_database_application(user=user, workspace=workspace)
    schedule = handler.create_schedule(workspace, interval="DAY")
    handler.create_snapshot(schedule.id, zero.id)
    assert AutomaticSnapshotLastRun.objects.count() == 0

    monkeypatch.setattr(
        "baserow.core.snapshots.handler.SnapshotHandler.is_snapshot_being_created",
        lambda self, application: True,
    )
    handler.create_snapshot(schedule.id, other.id)
    assert AutomaticSnapshotLastRun.objects.count() == 0
    assert Snapshot.objects.count() == 0


@pytest.mark.django_db(transaction=True)
def test_create_snapshot_failure_messages_and_notification(
    data_fixture, handler, monkeypatch
):
    from baserow.core.notifications.models import Notification

    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    application = data_fixture.create_database_application(
        user=user, workspace=workspace
    )
    schedule = handler.create_schedule(workspace, interval="DAY")

    def boom(self, snapshot, progress):
        raise RuntimeError("secret details")

    monkeypatch.setattr(
        "baserow.core.snapshots.handler.SnapshotHandler.perform_create", boom
    )
    handler.create_snapshot(schedule.id, application.id)
    last_run = AutomaticSnapshotLastRun.objects.get()
    assert last_run.error == "Something went wrong while creating the snapshot."
    assert "secret" not in last_run.error
    # The half created snapshot row is removed.
    assert Snapshot.objects.count() == 0
    assert Notification.objects.filter(type="automatic_snapshot_failed").count() == 1

    # The same error is not notified again.
    handler.create_snapshot(schedule.id, application.id)
    assert Notification.objects.filter(type="automatic_snapshot_failed").count() == 1
    notification = Notification.objects.get(type="automatic_snapshot_failed")
    assert notification.data["application_id"] == application.id
    assert notification.data["schedule_id"] == schedule.id
    assert notification.data["application_name"] == application.name

    # A success resets the error, so the next failure notifies again.
    monkeypatch.undo()
    handler.create_snapshot(schedule.id, application.id)
    assert AutomaticSnapshotLastRun.objects.get().error == ""
    monkeypatch.setattr(
        "baserow.core.snapshots.handler.SnapshotHandler.perform_create", boom
    )
    handler.create_snapshot(schedule.id, application.id)
    assert Notification.objects.filter(type="automatic_snapshot_failed").count() == 2


@pytest.mark.django_db
def test_create_snapshot_no_room_error(data_fixture, handler):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    application = data_fixture.create_database_application(
        user=user, workspace=workspace, max_snapshots=1
    )
    Snapshot.objects.create(
        name="manual",
        snapshot_from_application=application,
        snapshot_to_application=data_fixture.create_database_application(
            user=user, workspace=None
        ),
        created_by=user,
        protected=True,
    )
    schedule = handler.create_schedule(workspace, interval="DAY")
    handler.create_snapshot(schedule.id, application.id)
    assert AutomaticSnapshotLastRun.objects.get().error == (
        "There is not enough room to create a new snapshot."
    )


@pytest.mark.django_db(transaction=True)
def test_rotation_failure_still_records_success(data_fixture, handler, monkeypatch):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    application = data_fixture.create_database_application(
        user=user, workspace=workspace
    )
    schedule = handler.create_schedule(workspace, interval="DAY")

    def boom(self, application_id):
        raise RuntimeError("rotate")

    monkeypatch.setattr(
        "baserow.core.snapshots.handler.SnapshotHandler.rotate_after_create", boom
    )
    handler.create_snapshot(schedule.id, application.id)
    assert AutomaticSnapshotLastRun.objects.get().error == ""
    assert Snapshot.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_new_snapshot_deleted_right_away(data_fixture, handler, monkeypatch):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    application = data_fixture.create_database_application(
        user=user, workspace=workspace
    )
    schedule = handler.create_schedule(workspace, interval="DAY")

    def mark(self, application_id):
        Snapshot.objects.update(mark_for_deletion=True)

    monkeypatch.setattr(
        "baserow.core.snapshots.handler.SnapshotHandler.rotate_after_create", mark
    )
    handler.create_snapshot(schedule.id, application.id)
    assert "deleted right after it was created" in (
        AutomaticSnapshotLastRun.objects.get().error
    )


@pytest.mark.django_db
def test_task_chain_continues_after_failure(data_fixture, monkeypatch):
    from baserow.contrib.workspace_automation.snapshots import tasks

    calls = []

    def fake_create(self, schedule_id, application_id):
        calls.append(application_id)
        raise RuntimeError("fails")

    monkeypatch.setattr(
        "baserow.contrib.workspace_automation.snapshots.handler"
        ".AutomaticSnapshotScheduleHandler.create_snapshot",
        fake_create,
    )
    tasks.create_automatic_snapshot(1, 10, [11, 12])
    assert calls == [10, 11, 12]


@pytest.mark.django_db
def test_queue_task_chains_covered_applications(data_fixture, monkeypatch):
    from baserow.contrib.workspace_automation.snapshots import tasks

    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user, default_max_snapshots=5)
    apps = [
        data_fixture.create_database_application(user=user, workspace=workspace)
        for _ in range(2)
    ]
    schedule = AutomaticSnapshotScheduleHandler().create_schedule(
        workspace, interval="DAY"
    )
    sent = []
    monkeypatch.setattr(
        tasks.create_automatic_snapshot,
        "apply_async",
        lambda args, queue: sent.append((args, queue)),
    )
    tasks.queue_automatic_snapshots(schedule.id)
    assert sent == [([schedule.id, apps[0].id, [apps[1].id]], "export")]


@pytest.mark.django_db
def test_check_task_enqueues_due_schedules(data_fixture, monkeypatch):
    from baserow.contrib.workspace_automation.snapshots import tasks

    workspace = data_fixture.create_workspace()
    schedule = AutomaticSnapshotSchedule.objects.create(
        workspace=workspace,
        interval="DAY",
        next_run_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
    )
    queued = []
    monkeypatch.setattr(
        tasks.queue_automatic_snapshots, "delay", lambda sid: queued.append(sid)
    )
    tasks.check_automatic_snapshots_due()
    assert queued == [schedule.id]
