import traceback
from typing import Any, Dict, List, Optional

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import Count, QuerySet
from django.db.models.functions import Lower
from django.utils import timezone

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.table.models import Table
from baserow.core.models import Workspace

from ..models import DataScan, DataScanListItem, DataScanResult
from .constants import (
    FREQUENCIES,
    FREQUENCY_INTERVALS,
    FREQUENCY_MANUAL,
    PATTERN_MAX_LENGTH,
    SCAN_TIMEOUT,
    SCAN_TIMEOUT_ERROR,
    SCAN_TYPE_LIST_OF_VALUES,
    SCAN_TYPE_LIST_TABLE,
    SCAN_TYPE_PATTERN,
    SCAN_TYPES,
    SCANNABLE_FIELD_TYPES,
)
from .engine import DataScanEngine
from .exceptions import (
    DataScanAlreadyRunning,
    DataScanDoesNotExist,
    DataScanInvalid,
    DataScanResultDoesNotExist,
)

SCAN_FIELDS = (
    "name",
    "scan_type",
    "pattern",
    "frequency",
    "scan_all_workspaces",
    "whole_words",
)


class DataScanHandler:
    """
    Manages the data scans and runs them. The scans are only available to staff, which
    the API checks.
    """

    # Reading

    def get_scans(self) -> QuerySet:
        return DataScan.objects.annotate(results_count=Count("results"))

    def get_scan(self, scan_id: int, base_queryset: Optional[QuerySet] = None):
        queryset = base_queryset if base_queryset is not None else self.get_scans()
        try:
            return queryset.get(id=scan_id)
        except DataScan.DoesNotExist:
            raise DataScanDoesNotExist()

    def get_results(self) -> QuerySet:
        return DataScanResult.objects.select_related(
            "scan", "table__database__workspace", "field"
        )

    def get_result(self, result_id: int) -> DataScanResult:
        try:
            return DataScanResult.objects.get(id=result_id)
        except DataScanResult.DoesNotExist:
            raise DataScanResultDoesNotExist()

    def get_scannable_fields(self, table: Table) -> List[Field]:
        return [
            field
            for field in Field.objects.filter(table=table, trashed=False)
            .select_related("content_type")
            .order_by("order", "id")
            if field.get_type().type in SCANNABLE_FIELD_TYPES
        ]

    # Validation

    def _validate_source_field(self, source_table_id: int, source_field_id: int):
        table = Table.objects.filter(id=source_table_id, trashed=False).first()
        if table is None:
            raise DataScanInvalid(
                "source_table_id", "The specified source table does not exist."
            )
        field = Field.objects.filter(
            id=source_field_id, table=table, trashed=False
        ).first()
        if field is None:
            raise DataScanInvalid(
                "source_field_id", "The specified source field does not exist."
            )
        if field.get_type().type not in SCANNABLE_FIELD_TYPES:
            raise DataScanInvalid(
                "source_field_id",
                "The specified source field type is not compatible with data scanning.",
            )
        return table, field

    def _validate_values(
        self,
        scan_type: str,
        pattern: Optional[str],
        list_items: List[str],
        source_table_id: Optional[int],
        source_field_id: Optional[int],
    ):
        if scan_type == SCAN_TYPE_PATTERN:
            if not pattern:
                raise DataScanInvalid(
                    "pattern", "Pattern is required for pattern scan type."
                )
            if len(pattern) > PATTERN_MAX_LENGTH:
                raise DataScanInvalid(
                    "pattern",
                    f"The pattern can't be longer than {PATTERN_MAX_LENGTH} "
                    "characters.",
                )
        elif scan_type == SCAN_TYPE_LIST_OF_VALUES:
            if not [item for item in list_items if item.strip()]:
                raise DataScanInvalid(
                    "list_items",
                    "List items are required for list of values scan type.",
                )
        elif scan_type == SCAN_TYPE_LIST_TABLE:
            if source_table_id is None or source_field_id is None:
                raise DataScanInvalid(
                    "source_table_id",
                    "Source table and field are required for list table scan type.",
                )
            self._validate_source_field(source_table_id, source_field_id)

    def _get_workspaces(self, workspace_ids: List[int]) -> List[Workspace]:
        workspaces = list(Workspace.objects.filter(id__in=workspace_ids))
        if len(workspaces) != len(set(workspace_ids)):
            raise DataScanInvalid(
                "workspace_ids", "One or more of the workspaces don't exist."
            )
        return workspaces

    # Writing

    def create_scan(
        self,
        user: Optional[AbstractUser],
        name: str,
        scan_type: str,
        pattern: Optional[str] = None,
        frequency: str = FREQUENCY_MANUAL,
        scan_all_workspaces: bool = True,
        workspace_ids: Optional[List[int]] = None,
        list_items: Optional[List[str]] = None,
        source_table_id: Optional[int] = None,
        source_field_id: Optional[int] = None,
        whole_words: bool = True,
    ) -> DataScan:
        """
        :raises DataScanInvalid: When the values don't fit the type of the scan.
        """

        if scan_type not in SCAN_TYPES:
            raise DataScanInvalid("scan_type", "The scan type is not valid.")
        if frequency not in FREQUENCIES:
            raise DataScanInvalid("frequency", "The frequency is not valid.")
        list_items = list_items or []
        self._validate_values(
            scan_type, pattern, list_items, source_table_id, source_field_id
        )
        workspaces = (
            [] if scan_all_workspaces else self._get_workspaces(workspace_ids or [])
        )

        with transaction.atomic():
            scan = DataScan.objects.create(
                name=name,
                scan_type=scan_type,
                pattern=pattern if scan_type == SCAN_TYPE_PATTERN else None,
                frequency=frequency,
                scan_all_workspaces=scan_all_workspaces,
                created_by=user,
                source_table_id=(
                    source_table_id if scan_type == SCAN_TYPE_LIST_TABLE else None
                ),
                source_field_id=(
                    source_field_id if scan_type == SCAN_TYPE_LIST_TABLE else None
                ),
                whole_words=whole_words,
            )
            scan.workspaces.set(workspaces)
            if scan_type == SCAN_TYPE_LIST_OF_VALUES:
                self._set_list_items(scan, list_items)
        return scan

    def _set_list_items(self, scan: DataScan, list_items: List[str]) -> None:
        scan.list_items.all().delete()
        DataScanListItem.objects.bulk_create(
            [
                DataScanListItem(scan=scan, value=value)
                for value in dict.fromkeys(list_items)
                if value.strip()
            ]
        )

    def update_scan(self, scan: DataScan, **values: Any) -> DataScan:
        """
        Updates the scan. The results that can't belong to it anymore are deleted: all
        of them when the type or the pattern changes, the ones for values that were
        removed when the list changes.

        :raises DataScanAlreadyRunning: When the scan is running.
        :raises DataScanInvalid: When the values don't fit the type of the scan.
        """

        scan.refresh_from_db(fields=["is_running"])
        if scan.is_running:
            raise DataScanAlreadyRunning()

        original_type, original_pattern = scan.scan_type, scan.pattern
        new_type = values.get("scan_type", scan.scan_type)
        if new_type not in SCAN_TYPES:
            raise DataScanInvalid("scan_type", "The scan type is not valid.")
        if values.get("frequency", scan.frequency) not in FREQUENCIES:
            raise DataScanInvalid("frequency", "The frequency is not valid.")

        pattern = values.get("pattern", scan.pattern)
        list_items = values.get("list_items")
        existing_items = list(scan.list_items.values_list("value", flat=True))
        source_table_id = values.get("source_table_id", scan.source_table_id)
        source_field_id = values.get("source_field_id", scan.source_field_id)
        self._validate_values(
            new_type,
            pattern,
            list_items if list_items is not None else existing_items,
            source_table_id,
            source_field_id,
        )

        with transaction.atomic():
            for key in SCAN_FIELDS:
                if key in values:
                    setattr(scan, key, values[key])
            scan.pattern = pattern if new_type == SCAN_TYPE_PATTERN else None
            if new_type == SCAN_TYPE_LIST_TABLE:
                scan.source_table_id = source_table_id
                scan.source_field_id = source_field_id
            else:
                scan.source_table = None
                scan.source_field = None
            scan.save()

            if "workspace_ids" in values or "scan_all_workspaces" in values:
                if scan.scan_all_workspaces:
                    scan.workspaces.clear()
                else:
                    scan.workspaces.set(
                        self._get_workspaces(
                            values.get(
                                "workspace_ids",
                                list(scan.workspaces.values_list("id", flat=True)),
                            )
                        )
                    )

            if new_type != original_type or (
                new_type == SCAN_TYPE_PATTERN and pattern != original_pattern
            ):
                scan.results.all().delete()

            if new_type == SCAN_TYPE_LIST_OF_VALUES and list_items is not None:
                self._set_list_items(scan, list_items)
                kept = {item.strip().lower() for item in list_items if item.strip()}
                if kept:
                    scan.results.annotate(
                        matched_value_lower=Lower("matched_value")
                    ).exclude(matched_value_lower__in=kept).delete()
                else:
                    scan.results.all().delete()
            elif new_type != SCAN_TYPE_LIST_OF_VALUES:
                scan.list_items.all().delete()
        return scan

    def delete_scan(self, scan: DataScan) -> None:
        """
        :raises DataScanAlreadyRunning: When the scan is running.
        """

        scan.refresh_from_db(fields=["is_running"])
        if scan.is_running:
            raise DataScanAlreadyRunning()
        scan.delete()

    def delete_result(self, result: DataScanResult) -> None:
        result.delete()

    def mark_started(self, scan: DataScan) -> DataScan:
        """
        Marks the scan as running, so it can't be changed until it's done.

        :raises DataScanAlreadyRunning: When the scan is running already.
        """

        with transaction.atomic():
            locked = DataScan.objects.select_for_update().get(id=scan.id)
            if locked.is_running:
                raise DataScanAlreadyRunning()
            locked.is_running = True
            locked.last_run_started_at = timezone.now()
            locked.save(update_fields=["is_running", "last_run_started_at"])
        scan.is_running = True
        scan.last_run_started_at = locked.last_run_started_at
        return scan

    def trigger_scan(self, scan: DataScan) -> DataScan:
        """
        Starts a run of the scan in the background.

        :raises DataScanAlreadyRunning: When the scan is running.
        """

        from .tasks import run_data_scan

        self.mark_started(scan)
        transaction.on_commit(lambda: run_data_scan.delay(scan.id))
        return scan

    # Running

    def run_scan(self, scan_id: int) -> int:
        """
        Runs the scan and notifies the staff when there are new results. The error of a
        run that failed is stored on the scan.

        :return: The number of new results.
        """

        from .notification_types import DataScanNewResultsNotificationType

        scan = (
            DataScan.objects.select_related("source_table", "source_field")
            .filter(id=scan_id)
            .first()
        )
        if scan is None:
            return 0

        now = timezone.now()
        DataScan.objects.filter(id=scan.id).update(
            is_running=True, last_run_started_at=now, last_error=None
        )
        new_results = 0
        error = None
        try:
            with transaction.atomic():
                DataScanEngine(scan, now).run()
                # What isn't found anymore is resolved.
                scan.results.filter(last_identified_on__lt=now).delete()
                new_results = scan.results.filter(first_identified_on=now).count()
        except Exception:
            error = traceback.format_exc()
            new_results = 0
        finally:
            DataScan.objects.filter(id=scan.id).update(
                is_running=False,
                last_run_finished_at=timezone.now(),
                last_error=error,
            )

        if error is None and new_results > 0:
            DataScanNewResultsNotificationType.notify_staff(scan, new_results)
        return new_results

    def reset_stale_scans(self, now=None) -> int:
        """
        Resets the scans that have been running for too long, which means their
        worker died.

        :return: The number of scans that were reset.
        """

        now = now or timezone.now()
        return DataScan.objects.filter(
            is_running=True, last_run_started_at__lt=now - SCAN_TIMEOUT
        ).update(is_running=False, last_error=SCAN_TIMEOUT_ERROR)

    def get_due_scans(self, now=None) -> List[DataScan]:
        """
        :return: The scans that are not running and have to run again, because they
            never ran or their frequency has passed.
        """

        now = now or timezone.now()
        due = []
        scans = DataScan.objects.filter(is_running=False).exclude(
            frequency=FREQUENCY_MANUAL
        )
        for scan in scans:
            interval = FREQUENCY_INTERVALS.get(scan.frequency)
            if interval is None:
                continue
            if (
                scan.last_run_started_at is None
                or now - scan.last_run_started_at >= interval
            ):
                due.append(scan)
        return due

    # Structure, for choosing the source of a scan

    def get_workspace_structure(self, workspace: Workspace) -> List[Dict[str, Any]]:
        """
        :return: The databases of the workspace with their tables and the fields of
            each table that can be the source of a scan.
        """

        from baserow.contrib.database.models import Database

        structure = []
        databases = Database.objects.filter(workspace=workspace).order_by("order", "id")
        for database in databases:
            tables = []
            for table in Table.objects.filter(database=database).order_by(
                "order", "id"
            ):
                tables.append(
                    {
                        "id": table.id,
                        "name": table.name,
                        "fields": [
                            {
                                "id": field.id,
                                "name": field.name,
                                "type": field.get_type().type,
                            }
                            for field in self.get_scannable_fields(table)
                        ],
                    }
                )
            structure.append(
                {"id": database.id, "name": database.name, "tables": tables}
            )
        return structure
