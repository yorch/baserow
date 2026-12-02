from django.urls import re_path

from .views import (
    ApplicationAutomaticSnapshotScheduleView,
    WorkspaceAutomaticSnapshotScheduleBulkView,
    WorkspaceAutomaticSnapshotScheduleView,
)

app_name = "baserow.contrib.workspace_automation.api.snapshots"

urlpatterns = [
    re_path(
        r"application/(?P<application_id>[0-9]+)/$",
        ApplicationAutomaticSnapshotScheduleView.as_view(),
        name="application",
    ),
    re_path(
        r"workspace/(?P<workspace_id>[0-9]+)/bulk/$",
        WorkspaceAutomaticSnapshotScheduleBulkView.as_view(),
        name="workspace_bulk",
    ),
    re_path(
        r"workspace/(?P<workspace_id>[0-9]+)/$",
        WorkspaceAutomaticSnapshotScheduleView.as_view(),
        name="workspace",
    ),
]
