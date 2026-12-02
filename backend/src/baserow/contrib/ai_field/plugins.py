from django.urls import include, path

from baserow.core.registries import Plugin


class AIFieldPlugin(Plugin):
    type = "ai_field"

    def get_api_urls(self):
        from baserow.contrib.ai_field.api import urls as api_urls

        return [
            path("database/fields/", include(api_urls, namespace=self.type)),
        ]
