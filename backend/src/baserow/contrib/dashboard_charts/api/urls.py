from django.urls import re_path

from .views import DashboardLogoView

app_name = "baserow.contrib.dashboard_charts.api"

urlpatterns = [
    re_path(
        r"(?P<dashboard_id>[0-9]+)/premium/$",
        DashboardLogoView.as_view(),
        name="dashboard_logo",
    ),
]
