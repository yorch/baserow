from django.urls import include, path

from baserow.core.registries import Plugin


class ExportTypesPlugin(Plugin):
    type = "export_types"

    def get_api_urls(self):
        from .api import urls as api_urls

        return [
            path("database/views/", include(api_urls, namespace="export_types")),
        ]
