from typing import Callable, List

from django.conf import settings
from django.db import transaction
from django.db.models import F

from loguru import logger

from baserow.contrib.database.data_sync.exceptions import SyncError
from baserow.contrib.database.data_sync.models import DataSync, DataSyncSyncedProperty
from baserow.contrib.database.data_sync.registries import (
    TwoWaySyncStrategy,
    data_sync_type_registry,
)
from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.database.table.cache import invalidate_table_in_model_cache
from baserow.contrib.database.table.signals import table_updated

from .notification_types import (
    TwoWaySyncDeactivatedNotificationType,
    TwoWaySyncUpdateFailedNotificationType,
)


class RealtimePushTwoWaySyncStrategy(TwoWaySyncStrategy):
    """
    Pushes the changes made in the data sync table to the source immediately. Changes
    made in the source are not pulled in real-time. They arrive with the next manual
    or periodic sync.
    """

    type = "realtime_push"

    def before_enable(self, workspace=None):
        # Nothing to check, the strategy is always available.
        pass

    def _run(
        self, task_context, data_sync: DataSync, callback: Callable[[DataSync], object]
    ):
        data_sync = data_sync.specific
        try:
            result = callback(data_sync)
        except SyncError as e:
            retries = task_context.request.retries
            max_retries = settings.BASEROW_TWO_WAY_SYNC_MAX_RETRIES
            if retries < max_retries:
                raise task_context.retry(
                    exc=e, countdown=2**retries, max_retries=max_retries
                )
            self._register_failure(data_sync, str(e))
            return None

        if data_sync.two_way_sync_consecutive_failures:
            DataSync.objects.filter(id=data_sync.id).update(
                two_way_sync_consecutive_failures=0
            )
        return result

    def _register_failure(self, data_sync: DataSync, error: str):
        DataSync.objects.filter(id=data_sync.id).update(
            two_way_sync_consecutive_failures=F("two_way_sync_consecutive_failures") + 1
        )
        data_sync.refresh_from_db(fields=["two_way_sync_consecutive_failures"])
        logger.warning(
            "Two-way sync update of data sync {id} failed: {error}",
            id=data_sync.id,
            error=error,
        )
        TwoWaySyncUpdateFailedNotificationType.notify_admins(data_sync, error)

        if (
            data_sync.two_way_sync_consecutive_failures
            >= settings.BASEROW_TWO_WAY_SYNC_MAX_CONSECUTIVE_FAILURES
        ):
            self._deactivate(data_sync)

    def _deactivate(self, data_sync: DataSync):
        with transaction.atomic():
            locked = DataSync.objects.select_for_update().get(id=data_sync.id)
            if not locked.two_way_sync:
                return
            locked.two_way_sync = False
            locked.save(update_fields=["two_way_sync"])
            field_ids = list(
                DataSyncSyncedProperty.objects.filter(data_sync=locked).values_list(
                    "field_id", flat=True
                )
            )
            Field.objects.filter(id__in=field_ids, read_only=False).update(
                read_only=True
            )
            invalidate_table_in_model_cache(locked.table_id)

        TwoWaySyncDeactivatedNotificationType.notify_admins(data_sync)
        table_updated.send(
            self, table=data_sync.table, user=None, force_table_refresh=False
        )

    def rows_created(self, task_context, serialized_rows: List[dict], data_sync):
        data_sync_type = data_sync_type_registry.get_by_model(data_sync.specific_class)

        def callback(specific_data_sync):
            return data_sync_type.create_rows(serialized_rows, specific_data_sync)

        rows_to_update = self._run(task_context, data_sync, callback)

        # The source can generate values, like an auto incrementing primary key, that
        # must be written back to the Baserow row.
        rows_values = [
            row for row in (rows_to_update or []) if row and set(row.keys()) - {"id"}
        ]
        if rows_values:
            with transaction.atomic():
                RowHandler().force_update_rows(
                    user=None,
                    table=data_sync.table,
                    rows_values=rows_values,
                    signal_params={"skip_two_way_sync": True},
                )

    def rows_updated(
        self,
        task_context,
        serialized_rows: List[dict],
        data_sync,
        updated_field_ids: List[int],
    ):
        data_sync_type = data_sync_type_registry.get_by_model(data_sync.specific_class)
        self._run(
            task_context,
            data_sync,
            lambda specific: data_sync_type.update_rows(
                serialized_rows, specific, updated_field_ids
            ),
        )

    def rows_deleted(self, task_context, serialized_rows: List[dict], data_sync):
        data_sync_type = data_sync_type_registry.get_by_model(data_sync.specific_class)
        self._run(
            task_context,
            data_sync,
            lambda specific: data_sync_type.delete_rows(serialized_rows, specific),
        )
