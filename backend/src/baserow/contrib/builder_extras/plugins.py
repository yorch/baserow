from django.urls import include, path

from baserow.core.registries import Plugin


class BuilderExtrasPlugin(Plugin):
    type = "builder_extras"

    def get_api_urls(self):
        from .api import urls as api_urls

        return [
            path("builder_extras/", include(api_urls, namespace=self.type)),
        ]
