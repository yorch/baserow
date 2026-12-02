from django.urls import include, path

from baserow.core.registries import Plugin


class WorkspaceAutomationPlugin(Plugin):
    type = "workspace_automation"

    def get_api_urls(self):
        from .api.snapshots import urls as snapshot_urls

        return [
            path(
                "automatic-snapshots/",
                include(snapshot_urls, namespace=f"{self.type}_snapshots"),
            ),
        ]
