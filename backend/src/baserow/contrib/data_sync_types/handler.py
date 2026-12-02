from datetime import time
from typing import Optional

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import ExtractMinute, ExtractSecond
from django.utils import timezone

from loguru import logger

from baserow.contrib.database.api.data_sync.errors import (
    ERROR_SYNC_DATA_SYNC_ALREADY_RUNNING,
)
from baserow.contrib.database.data_sync.handler import DataSyncHandler
from baserow.contrib.database.data_sync.models import (
    DATA_SYNC_JOB_TRIGGERED_BY_PERIODIC,
    DataSync,
)
from baserow.contrib.database.data_sync.operations import (
    GetIncludingPublicValuesOperationType,
    SyncTableOperationType,
)
from baserow.core.handler import CoreHandler
from baserow.core.jobs.constants import JOB_FAILED
from baserow.core.jobs.exceptions import MaxJobCountExceeded
from baserow.core.jobs.handler import JobHandler

from .constants import (
    DATA_SYNC_INTERVAL_DAILY,
    DATA_SYNC_INTERVAL_HOURLY,
    DATA_SYNC_INTERVAL_MANUAL,
    DEACTIVATION_REASON_FAILURE,
)
from .models import PeriodicDataSyncInterval


class EnterpriseDataSyncHandler:
    def get_periodic_data_sync_interval(
        self, user: AbstractUser, data_sync_id: int
    ) -> Optional[PeriodicDataSyncInterval]:
        """
        Returns the periodic interval of the data sync, or `None` if it has never
        been configured.

        :raises DataSyncDoesNotExist: When the data sync doesn't exist.
        :raises UserNotInWorkspace: When the user doesn't have access.
        """

        data_sync = DataSyncHandler().get_data_sync(data_sync_id)
        CoreHandler().check_permissions(
            user,
            GetIncludingPublicValuesOperationType.type,
            workspace=data_sync.table.database.workspace,
            context=data_sync.table,
        )
        return PeriodicDataSyncInterval.objects.filter(data_sync=data_sync).first()

    def update_periodic_data_sync_interval(
        self,
        user: AbstractUser,
        data_sync: DataSync,
        interval: str,
        when: Optional[time],
    ) -> PeriodicDataSyncInterval:
        """
        Creates or updates the periodic interval of the data sync. Saving it always
        activates it again, and the user becomes the authorized user.

        :param user: The user on whose behalf the periodic syncs are executed.
        :param data_sync: The data sync of which the interval must be updated.
        :param interval: One of the `DATA_SYNC_INTERVAL_*` constants.
        :param when: The UTC time of the day (daily), or minute and second (hourly).
        """

        CoreHandler().check_permissions(
            user,
            SyncTableOperationType.type,
            workspace=data_sync.table.database.workspace,
            context=data_sync.table,
        )

        if when is None:
            when = time(0, 0, 0)

        periodic_interval, _ = PeriodicDataSyncInterval.objects.update_or_create(
            data_sync=data_sync,
            defaults={
                "interval": interval,
                "when": when,
                "authorized_user": user,
                "automatically_deactivated": False,
                "deactivation_reason": None,
                "consecutive_failed_count": 0,
            },
        )
        return periodic_interval

    def call_periodic_data_sync_syncs_that_are_due(self):
        """
        Selects the periodic data syncs that are due, marks them as synced and
        dispatches a task for each of them. Must run inside a transaction.
        """

        from .tasks import sync_periodic_data_sync

        now = timezone.now()
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        start_of_hour = now.replace(minute=0, second=0, microsecond=0)

        daily = (
            Q(interval=DATA_SYNC_INTERVAL_DAILY)
            & (
                Q(last_periodic_sync__isnull=True)
                | Q(last_periodic_sync__lt=start_of_day)
            )
            & Q(when__lte=now.time())
        )
        hourly = (
            Q(interval=DATA_SYNC_INTERVAL_HOURLY)
            & (
                Q(last_periodic_sync__isnull=True)
                | Q(last_periodic_sync__lt=start_of_hour)
            )
            & (
                Q(when_minute__lt=now.minute)
                | Q(when_minute=now.minute, when_second__lte=now.second)
            )
        )

        due = list(
            PeriodicDataSyncInterval.objects.annotate(
                when_minute=ExtractMinute("when"), when_second=ExtractSecond("when")
            )
            .filter(automatically_deactivated=False, data_sync__table__trashed=False)
            .filter(daily | hourly)
            .select_related("data_sync")
            .select_for_update(of=("self", "data_sync"), skip_locked=True)
        )
        if not due:
            return 0

        for periodic_interval in due:
            periodic_interval.last_periodic_sync = now
        PeriodicDataSyncInterval.objects.bulk_update(due, ["last_periodic_sync"])

        for periodic_interval in due:
            periodic_id = periodic_interval.id
            transaction.on_commit(
                lambda periodic_id=periodic_id: sync_periodic_data_sync.delay(
                    periodic_id
                )
            )
        return len(due)

    def sync_periodic_data_sync(self, periodic_data_sync_id: int) -> bool:
        """
        Runs the sync of the periodic data sync as a regular sync job on behalf of the
        authorized user, and keeps track of consecutive failures.

        :return: `True` if the sync ran and succeeded.
        """

        periodic_interval = (
            PeriodicDataSyncInterval.objects.select_related(
                "authorized_user", "data_sync"
            )
            .filter(id=periodic_data_sync_id, automatically_deactivated=False)
            .exclude(interval=DATA_SYNC_INTERVAL_MANUAL)
            .first()
        )
        if periodic_interval is None:
            return False

        failed = False
        try:
            if periodic_interval.authorized_user is None:
                raise ValueError("The periodic data sync has no authorized user.")
            job = JobHandler().create_and_start_job(
                periodic_interval.authorized_user,
                "sync_data_sync_table",
                sync=True,
                data_sync_id=periodic_interval.data_sync_id,
                triggered_by=DATA_SYNC_JOB_TRIGGERED_BY_PERIODIC,
            )
            if job.state == JOB_FAILED:
                already_running = (
                    job.human_readable_error == ERROR_SYNC_DATA_SYNC_ALREADY_RUNNING[2]
                )
                if already_running:
                    return False
                failed = True
        except MaxJobCountExceeded:
            return False
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "Periodic data sync {id} failed: {error}",
                id=periodic_data_sync_id,
                error=str(e),
            )
            failed = True

        self._register_result(periodic_data_sync_id, failed)
        return not failed

    def _register_result(self, periodic_data_sync_id: int, failed: bool):
        from .notification_types import PeriodicDataSyncDeactivatedNotificationType

        with transaction.atomic():
            periodic_interval = (
                PeriodicDataSyncInterval.objects.select_for_update(of=("self",))
                .select_related("authorized_user", "data_sync__table__database")
                .get(id=periodic_data_sync_id)
            )
            if failed:
                periodic_interval.consecutive_failed_count += 1
                max_errors = settings.BASEROW_ENTERPRISE_MAX_PERIODIC_DATA_SYNC_CONSECUTIVE_ERRORS
                if periodic_interval.consecutive_failed_count >= max_errors:
                    periodic_interval.automatically_deactivated = True
                    periodic_interval.deactivation_reason = DEACTIVATION_REASON_FAILURE
                    transaction.on_commit(
                        lambda: (
                            PeriodicDataSyncDeactivatedNotificationType.notify_authorized_user(
                                periodic_interval
                            )
                        )
                    )
                periodic_interval.save()
            elif periodic_interval.consecutive_failed_count > 0:
                periodic_interval.consecutive_failed_count = 0
                periodic_interval.save(update_fields=["consecutive_failed_count"])
