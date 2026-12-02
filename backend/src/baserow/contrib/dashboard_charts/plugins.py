from django.urls import include, path

from baserow.core.registries import Plugin


class DashboardChartsPlugin(Plugin):
    """Registers the API endpoints of the dashboard chart features."""

    type = "dashboard_charts"

    def get_api_urls(self):
        from .api import urls

        return [path("dashboard/", include(urls, namespace=self.type))]
