from django.conf import settings
from django.db import models
from django.db.models import Q

from baserow.contrib.integrations.core.constants import (
    PERIODIC_INTERVAL_CHOICES,
    PERIODIC_TIMEZONE_DEFAULT,
)
from baserow.core.models import Application, Workspace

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
