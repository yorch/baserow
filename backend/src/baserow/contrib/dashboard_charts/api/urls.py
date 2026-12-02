from django.urls import re_path

from .views import PremiumDashboardAttributesView

app_name = "baserow.contrib.dashboard_charts.api"

urlpatterns = [
    re_path(
        r"(?P<dashboard_id>[0-9]+)/premium/$",
        PremiumDashboardAttributesView.as_view(),
        name="premium_dashboard_attributes",
    ),
]
