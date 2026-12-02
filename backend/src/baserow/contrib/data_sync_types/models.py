from datetime import time

from django.conf import settings
from django.db import models

from baserow.contrib.database.data_sync.models import DataSync

from .constants import (
    DATA_SYNC_INTERVAL_DAILY,
    DATA_SYNC_INTERVAL_HOURLY,
    DATA_SYNC_INTERVAL_MANUAL,
    DEACTIVATION_REASON_FAILURE,
    DEACTIVATION_REASON_LICENSE_UNAVAILABLE,
    JIRA_ISSUES_DATA_SYNC_API_TOKEN,
    JIRA_ISSUES_DATA_SYNC_PERSONAL_ACCESS_TOKEN,
)


class LocalBaserowTableDataSync(DataSync):
    source_table = models.ForeignKey(
        "database.Table",
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="The source table containing the data you would like to get the "
        "data from.",
    )
    # Deliberately not a foreign key: if the view is deleted, the sync must start
    # failing instead of silently syncing the whole table.
    source_table_view_id = models.PositiveIntegerField(
        null=True,
        help_text="If provided, then only the visible fields and rows matching the "
        "filters of this view are synced.",
    )
    authorized_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="The user on whose behalf the source table is read.",
    )


class JiraIssuesDataSync(DataSync):
    jira_url = models.URLField(
        max_length=2000, help_text="The base URL of the Jira instance."
    )
    jira_project_key = models.CharField(
        max_length=255,
        blank=True,
        help_text="Optionally only sync the issues of this project.",
    )
    jira_authentication = models.CharField(
        max_length=32,
        choices=(
            (JIRA_ISSUES_DATA_SYNC_API_TOKEN, JIRA_ISSUES_DATA_SYNC_API_TOKEN),
            (
                JIRA_ISSUES_DATA_SYNC_PERSONAL_ACCESS_TOKEN,
                JIRA_ISSUES_DATA_SYNC_PERSONAL_ACCESS_TOKEN,
            ),
        ),
        default=JIRA_ISSUES_DATA_SYNC_API_TOKEN,
        db_default=JIRA_ISSUES_DATA_SYNC_API_TOKEN,
    )
    jira_username = models.CharField(max_length=255, blank=True)
    jira_api_token = models.CharField(max_length=255)


class GitHubIssuesDataSync(DataSync):
    github_issues_owner = models.CharField(max_length=255)
    github_issues_repo = models.CharField(max_length=255)
    github_issues_api_token = models.CharField(max_length=255)


class GitLabIssuesDataSync(DataSync):
    gitlab_url = models.URLField(max_length=2000, default="https://gitlab.com")
    gitlab_project_id = models.CharField(max_length=255)
    gitlab_access_token = models.CharField(max_length=255)


class HubSpotContactsDataSync(DataSync):
    hubspot_access_token = models.CharField(max_length=255)


class PeriodicDataSyncInterval(models.Model):
    data_sync = models.OneToOneField(
        DataSync, on_delete=models.CASCADE, related_name="periodic_interval"
    )
    last_periodic_sync = models.DateTimeField(null=True, blank=True)
    interval = models.CharField(
        max_length=10,
        choices=(
            (DATA_SYNC_INTERVAL_MANUAL, DATA_SYNC_INTERVAL_MANUAL),
            (DATA_SYNC_INTERVAL_DAILY, DATA_SYNC_INTERVAL_DAILY),
            (DATA_SYNC_INTERVAL_HOURLY, DATA_SYNC_INTERVAL_HOURLY),
        ),
        default=DATA_SYNC_INTERVAL_MANUAL,
        db_default=DATA_SYNC_INTERVAL_MANUAL,
    )
    when = models.TimeField(
        default=time(0, 0, 0),
        db_default=time(0, 0, 0),
        help_text="UTC time of day (daily) or minute and second of the hour "
        "(hourly) at which the sync runs.",
    )
    automatically_deactivated = models.BooleanField(
        default=False,
        db_default=False,
        help_text="Set when the periodic sync failed too many times consecutively.",
    )
    consecutive_failed_count = models.SmallIntegerField(default=0, db_default=0)
    deactivation_reason = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        choices=(
            (DEACTIVATION_REASON_FAILURE, DEACTIVATION_REASON_FAILURE),
            (
                DEACTIVATION_REASON_LICENSE_UNAVAILABLE,
                DEACTIVATION_REASON_LICENSE_UNAVAILABLE,
            ),
        ),
    )
    authorized_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="The user on whose behalf the periodic sync is executed.",
    )
