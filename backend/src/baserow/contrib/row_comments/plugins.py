from django.urls import include, path

from baserow.core.registries import Plugin


class RowCommentsPlugin(Plugin):
    type = "row_comments"

    def get_api_urls(self):
        from .api import urls as api_urls

        return [
            path("row_comments/", include(api_urls, namespace=self.type)),
        ]
