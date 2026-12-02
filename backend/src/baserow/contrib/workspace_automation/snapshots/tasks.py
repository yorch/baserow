from typing import List

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from celery_singleton import DuplicateTaskError, Singleton
from loguru import logger

from baserow.config.celery import app


@app.task(
    queue="export",
    base=Singleton,
    lock_expiry=60,
    time_limit=60,
    soft_time_limit=50,
)
def check_automatic_snapshots_due():
    """
    Moves the schedules that are due to their next run and starts their snapshots.
    """

    from .handler import AutomaticSnapshotScheduleHandler

    with transaction.atomic():
        due_ids = AutomaticSnapshotScheduleHandler().run_due_schedules(timezone.now())

    for schedule_id in due_ids:
        queue_automatic_snapshots.delay(schedule_id)


@app.task(queue="export")
def queue_automatic_snapshots(schedule_id: int):
    """
    Starts the snapshots of the applications a run of the schedule covers. They're
    created one after the other, so a run only occupies one worker.
    """

    from .handler import AutomaticSnapshotScheduleHandler

    application_ids = (
        AutomaticSnapshotScheduleHandler().get_application_ids_to_snapshot(schedule_id)
    )
    if not application_ids:
        return
    _enqueue_next(schedule_id, application_ids)


def _enqueue_next(schedule_id: int, application_ids: List[int]):
    if not application_ids:
        return
    # An application whose snapshot is already queued or running is skipped, so the
    # rest of the run isn't lost.
    for index, application_id in enumerate(application_ids):
        try:
            create_automatic_snapshot.apply_async(
                args=[schedule_id, application_id, application_ids[index + 1 :]],
                queue=settings.BASEROW_ENTERPRISE_AUTOMATIC_SNAPSHOTS_QUEUE_NAME,
            )
            return
        except DuplicateTaskError:
            continue


@app.task(
    base=Singleton,
    unique_on="application_id",
    raise_on_duplicate=True,
    lock_expiry=settings.BASEROW_JOB_SOFT_TIME_LIMIT + 60,
    soft_time_limit=settings.BASEROW_JOB_SOFT_TIME_LIMIT,
    time_limit=settings.BASEROW_JOB_SOFT_TIME_LIMIT + 60,
)
def create_automatic_snapshot(
    schedule_id: int, application_id: int, remaining_application_ids: List[int]
):
    """
    Creates the automatic snapshot of one application. The next application of the
    run is always started, so one that fails doesn't stop the others.
    """

    from .handler import AutomaticSnapshotScheduleHandler

    try:
        AutomaticSnapshotScheduleHandler().create_snapshot(schedule_id, application_id)
    except Exception:
        logger.exception(
            f"The automatic snapshot of application {application_id} failed."
        )
    finally:
        _enqueue_next(schedule_id, remaining_application_ids)


@app.on_after_finalize.connect
def setup_automatic_snapshot_periodic_tasks(sender, **kwargs):
    sender.add_periodic_task(
        settings.INTEGRATIONS_PERIODIC_TASK_CRONTAB,
        check_automatic_snapshots_due.s(),
        name="check-automatic-snapshots-due",
    )
