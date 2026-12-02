from datetime import timedelta

from django.conf import settings
from django.db import transaction

from celery_singleton import Singleton

from baserow.config.celery import app

PERIODIC_DATA_SYNC_TASK_LIMIT_SECONDS = 60 * 5


@app.task(
    bind=True,
    queue="export",
    base=Singleton,
    raise_on_duplicate=False,
    soft_time_limit=PERIODIC_DATA_SYNC_TASK_LIMIT_SECONDS,
    time_limit=PERIODIC_DATA_SYNC_TASK_LIMIT_SECONDS,
    lock_expiry=PERIODIC_DATA_SYNC_TASK_LIMIT_SECONDS,
)
def call_periodic_data_sync_syncs_that_are_due(self):
    from .handler import EnterpriseDataSyncHandler

    with transaction.atomic():
        EnterpriseDataSyncHandler().call_periodic_data_sync_syncs_that_are_due()


@app.task(queue="export")
def sync_periodic_data_sync(periodic_data_sync_id: int):
    from .handler import EnterpriseDataSyncHandler

    return EnterpriseDataSyncHandler().sync_periodic_data_sync(periodic_data_sync_id)


@app.on_after_finalize.connect
def setup_periodic_tasks(sender, **kwargs):
    sender.add_periodic_task(
        timedelta(
            minutes=settings.BASEROW_ENTERPRISE_PERIODIC_DATA_SYNC_CHECK_INTERVAL_MINUTES
        ),
        call_periodic_data_sync_syncs_that_are_due.s(),
    )
