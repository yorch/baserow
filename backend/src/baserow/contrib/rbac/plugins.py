from django.urls import include, path

from baserow.core.registries import Plugin


class RbacPlugin(Plugin):
    type = "rbac"

    def get_api_urls(self):
        from .api.roles import urls as role_urls
        from .api.teams import urls as team_urls

        return [
            path("role/", include(role_urls, namespace="role")),
            path("teams/", include(team_urls, namespace="teams")),
        ]
