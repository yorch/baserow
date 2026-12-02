from django.urls import include, path

from baserow.core.registries import Plugin


class AssistantPlugin(Plugin):
    type = "assistant"

    def get_api_urls(self):
        from .api import urls as api_urls

        return [path("assistant/", include(api_urls, namespace=self.type))]
