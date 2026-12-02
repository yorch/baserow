from django.urls import include, path

from baserow.core.registries import Plugin


class SsoPlugin(Plugin):
    type = "sso"

    def get_api_urls(self):
        from .api.admin import urls as admin_urls
        from .api.sso import urls as sso_urls

        return [
            path("sso/", include(sso_urls, namespace="sso")),
            path(
                "admin/auth-provider/",
                include(admin_urls, namespace="admin_auth_provider"),
            ),
        ]
