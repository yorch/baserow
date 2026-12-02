from datetime import timedelta

from celery_singleton import DuplicateTaskError, Singleton
from loguru import logger

from baserow.config.celery import app

SCAN_TIME_LIMIT = 2 * 60 * 60
CHECK_TIME_LIMIT = 15 * 60


@app.task(
    queue="export",
    base=Singleton,
    unique_on="scan_id",
    raise_on_duplicate=False,
    lock_expiry=SCAN_TIME_LIMIT + 60,
    soft_time_limit=SCAN_TIME_LIMIT,
    time_limit=SCAN_TIME_LIMIT + 60,
)
def run_data_scan(scan_id: int):
    """
    Runs a data scan.

    :param scan_id: The id of the scan to run.
    """

    from .handler import DataScanHandler

    DataScanHandler().run_scan(scan_id)


@app.task(
    queue="export",
    base=Singleton,
    lock_expiry=CHECK_TIME_LIMIT,
    soft_time_limit=CHECK_TIME_LIMIT - 30,
    time_limit=CHECK_TIME_LIMIT,
)
def check_data_scans_due():
    """
    Resets the scans that have been running for too long and starts the scans of
    which the frequency has passed.
    """

    from .handler import DataScanHandler

    handler = DataScanHandler()
    reset = handler.reset_stale_scans()
    if reset:
        logger.warning(f"{reset} data scans were running for too long and were reset.")

    for scan in handler.get_due_scans():
        try:
            handler.mark_started(scan)
        except Exception:
            continue
        try:
            run_data_scan.delay(scan.id)
        except DuplicateTaskError:
            pass


@app.on_after_finalize.connect
def setup_data_scan_periodic_tasks(sender, **kwargs):
    sender.add_periodic_task(
        timedelta(minutes=15),
        check_data_scans_due.s(),
        name="check-data-scans-due",
    )
