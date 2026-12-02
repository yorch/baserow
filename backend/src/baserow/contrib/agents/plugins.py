from django.urls import include, path

from baserow.core.registries import Plugin


class AgentsPlugin(Plugin):
    type = "agents"

    def get_api_urls(self):
        from baserow.contrib.agents.api import participation_urls, urls

        return [
            path(
                "agent/public-chat/",
                include(
                    (urls.urlpatterns, "public_chat"), namespace="agent_public_chat"
                ),
            ),
            path(
                "chat-runs/agent-public-chat/",
                include(
                    (urls.stream_urlpatterns, "public_chat_stream"),
                    namespace="agent_public_chat_stream",
                ),
            ),
            path(
                "agent/",
                include(
                    (participation_urls.urlpatterns, "participation"),
                    namespace="agent_permissions",
                ),
            ),
        ]
