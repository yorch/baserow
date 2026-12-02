from django.conf import settings
from django.db import models
from django.db.models import Q

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.table.models import Table
from baserow.contrib.integrations.core.constants import (
    PERIODIC_INTERVAL_CHOICES,
    PERIODIC_TIMEZONE_DEFAULT,
)
from baserow.core.jobs.models import Job
from baserow.core.models import Application, Workspace

from .scanner.constants import (
    FREQUENCY_CHOICES,
    FREQUENCY_MANUAL,
    SCAN_TYPE_CHOICES,
)

User = settings.AUTH_USER_MODEL


class AutomaticSnapshotSchedule(models.Model):
    """
    When the applications of a workspace are snapshotted automatically. A schedule
    without an application is the default of the workspace, the applications that
    don't have a schedule of their own follow it.
    """

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name="automatic_snapshot_schedules",
    )
    application = models.ForeignKey(
        Application,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="automatic_snapshot_schedules",
        help_text="Empty for the default schedule of the workspace.",
    )
    enabled = models.BooleanField(default=True)
    interval = models.CharField(max_length=10, choices=PERIODIC_INTERVAL_CHOICES)
    timezone = models.CharField(max_length=255, default=PERIODIC_TIMEZONE_DEFAULT)
    minute = models.SmallIntegerField(
        default=0,
        help_text="The minute of the hour. For the minute interval it's the number "
        "of minutes between two runs.",
    )
    hour = models.SmallIntegerField(default=0)
    day_of_week = models.SmallIntegerField(default=0, help_text="0 is Monday.")
    day_of_month = models.SmallIntegerField(default=1)
    next_run_at = models.DateTimeField(null=True, blank=True, db_index=True)
    paused_reason = models.CharField(max_length=32, null=True, blank=True)

    class Meta:
        ordering = ("id",)
        constraints = [
            models.UniqueConstraint(
                fields=["application"],
                condition=Q(application__isnull=False),
                name="unique_automatic_snapshot_schedule_application",
            ),
            models.UniqueConstraint(
                fields=["workspace"],
                condition=Q(application__isnull=True),
                name="unique_automatic_snapshot_schedule_workspace_default",
            ),
        ]


class AutomaticSnapshotLastRun(models.Model):
    """
    The outcome of the latest automatic snapshot of an application.
    """

    application = models.OneToOneField(
        Application,
        on_delete=models.CASCADE,
        related_name="automatic_snapshot_last_run",
    )
    schedule = models.ForeignKey(
        AutomaticSnapshotSchedule,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    finished_at = models.DateTimeField()
    error = models.TextField(default="", db_default="", blank=True)


class DataScan(models.Model):
    """
    A search of the data of the instance for sensitive content: a pattern, a list
    of values or the values of a column of a table.
    """

    name = models.CharField(max_length=255)
    scan_type = models.CharField(max_length=32, choices=SCAN_TYPE_CHOICES)
    pattern = models.TextField(null=True, blank=True)
    frequency = models.CharField(
        max_length=16, choices=FREQUENCY_CHOICES, default=FREQUENCY_MANUAL
    )
    scan_all_workspaces = models.BooleanField(default=True)
    workspaces = models.ManyToManyField(Workspace, blank=True, related_name="+")
    is_running = models.BooleanField(default=False)
    last_run_started_at = models.DateTimeField(null=True, blank=True)
    last_run_finished_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_on = models.DateTimeField(auto_now_add=True)
    updated_on = models.DateTimeField(auto_now=True)
    source_table = models.ForeignKey(
        Table, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    source_field = models.ForeignKey(
        Field, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    whole_words = models.BooleanField(default=True, db_default=True)

    class Meta:
        ordering = ("-created_on",)


class DataScanListItem(models.Model):
    scan = models.ForeignKey(
        DataScan, on_delete=models.CASCADE, related_name="list_items"
    )
    value = models.TextField()

    class Meta:
        ordering = ("id",)


class DataScanResult(models.Model):
    """
    A cell that matched a scan.
    """

    scan = models.ForeignKey(DataScan, on_delete=models.CASCADE, related_name="results")
    table = models.ForeignKey(Table, on_delete=models.CASCADE, related_name="+")
    field = models.ForeignKey(Field, on_delete=models.CASCADE, related_name="+")
    row_id = models.PositiveIntegerField()
    matched_value = models.TextField()
    first_identified_on = models.DateTimeField(db_index=True)
    last_identified_on = models.DateTimeField()

    class Meta:
        ordering = ("-first_identified_on", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=["scan", "table", "row_id", "field"],
                name="unique_data_scan_result_cell",
            )
        ]
        indexes = [
            models.Index(
                fields=["scan", "first_identified_on"],
                name="datascanresult_scan_first_idx",
            )
        ]


class DataScanResultExportJob(Job):
    export_charset = models.CharField(max_length=32, default="utf-8")
    csv_column_separator = models.CharField(max_length=32, default=",")
    csv_first_row_header = models.BooleanField(default=True)
    filter_scan_id = models.PositiveIntegerField(null=True, blank=True)
    exported_file_name = models.TextField(null=True, blank=True)

    @property
    def url(self):
        """
        :return: The url of the exported file, `None` as long as there's no file.
        """

        from baserow.contrib.database.export.handler import ExportHandler
        from baserow.core.storage import get_default_storage

        if not self.exported_file_name:
            return None
        return get_default_storage().url(
            ExportHandler.export_file_path(self.exported_file_name)
        )
