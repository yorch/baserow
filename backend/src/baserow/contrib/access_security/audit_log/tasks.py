from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from celery_singleton import Singleton

from baserow.config.celery import app

from .constants import CLEANUP_BATCH_SIZE


def delete_old_entries(batch_size: int = CLEANUP_BATCH_SIZE) -> int:
    """
    Deletes the entries older than the retention period, the oldest first and in
    batches, so a large backlog doesn't hold a lock on the table for long.

    :return: The number of deleted entries.
    """

    from ..models import AuditLogEntry

    threshold = timezone.now() - timedelta(
        days=settings.BASEROW_ENTERPRISE_AUDIT_LOG_RETENTION_DAYS
    )
    total = 0
    while True:
        ids = list(
            AuditLogEntry.objects.filter(action_timestamp__lt=threshold)
            .order_by("action_timestamp")
            .values_list("id", flat=True)[:batch_size]
        )
        if ids:
            AuditLogEntry.objects.filter(id__in=ids).delete()
        total += len(ids)
        if len(ids) < batch_size:
            return total


@app.task(
    bind=True,
    queue="export",
    base=Singleton,
    raise_on_duplicate=False,
    lock_expiry=settings.BASEROW_ENTERPRISE_AUDIT_LOG_CLEANUP_INTERVAL_MINUTES * 60,
    soft_time_limit=settings.BASEROW_ENTERPRISE_AUDIT_LOG_CLEANUP_INTERVAL_MINUTES * 60,
    time_limit=settings.BASEROW_ENTERPRISE_AUDIT_LOG_CLEANUP_INTERVAL_MINUTES * 60,
)
def clean_up_audit_log_entries(self):
    delete_old_entries()


@app.on_after_finalize.connect
def setup_audit_log_periodic_tasks(sender, **kwargs):
    sender.add_periodic_task(
        timedelta(
            minutes=settings.BASEROW_ENTERPRISE_AUDIT_LOG_CLEANUP_INTERVAL_MINUTES
        ),
        clean_up_audit_log_entries.s(),
        name="clean-up-audit-log-entries",
    )
