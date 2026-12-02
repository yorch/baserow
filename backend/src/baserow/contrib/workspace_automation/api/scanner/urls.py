from django.urls import re_path

from .views import (
    DataScanResultsExportView,
    DataScanResultsView,
    DataScanResultView,
    DataScansView,
    DataScanTriggerView,
    DataScanView,
    DataScanWorkspaceStructureView,
)

app_name = "baserow.contrib.workspace_automation.api.scanner"

urlpatterns = [
    re_path(r"scans/$", DataScansView.as_view(), name="scans"),
    re_path(r"scans/(?P<scan_id>[0-9]+)/$", DataScanView.as_view(), name="scan"),
    re_path(
        r"scans/(?P<scan_id>[0-9]+)/trigger/$",
        DataScanTriggerView.as_view(),
        name="trigger",
    ),
    re_path(r"results/$", DataScanResultsView.as_view(), name="results"),
    re_path(r"results/export/$", DataScanResultsExportView.as_view(), name="export"),
    re_path(
        r"results/(?P<result_id>[0-9]+)/$",
        DataScanResultView.as_view(),
        name="result",
    ),
    re_path(
        r"workspace-structure/(?P<workspace_id>[0-9]+)/$",
        DataScanWorkspaceStructureView.as_view(),
        name="workspace_structure",
    ),
]
