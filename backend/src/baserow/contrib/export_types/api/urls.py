from django.urls import re_path

from .views import ExportPublicViewView, GetPublicViewExportView

app_name = "baserow.contrib.export_types.api"

urlpatterns = [
    re_path(
        r"(?P<slug>[-\w]+)/export-public-view/$",
        ExportPublicViewView.as_view(),
        name="export_public_view",
    ),
    re_path(
        r"get-public-view-export/(?P<job_id>[-\w.]+)/$",
        GetPublicViewExportView.as_view(),
        name="get_public_view_export",
    ),
]
