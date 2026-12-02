from django.urls import include, path

from baserow.core.registries import Plugin


class DataSyncTypesPlugin(Plugin):
    type = "data_sync_types"

    def get_api_urls(self):
        from .api import urls as api_urls

        return [
            path("data-sync/", include(api_urls, namespace=self.type)),
        ]
