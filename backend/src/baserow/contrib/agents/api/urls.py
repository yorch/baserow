from django.urls import re_path

from .views import (
    PublicChatAuthView,
    PublicChatConversationsView,
    PublicChatConversationView,
    PublicChatMessagesView,
    PublicChatStopView,
    PublicChatStreamView,
    PublicChatView,
    PublicChatWidgetScriptView,
)

app_name = "baserow.contrib.agents.api"

SLUG = r"(?P<slug>[-\w]+)"

urlpatterns = [
    re_path(rf"^{SLUG}/$", PublicChatView.as_view(), name="info"),
    re_path(rf"^{SLUG}/auth/$", PublicChatAuthView.as_view(), name="auth"),
    re_path(
        rf"^{SLUG}/conversations/$",
        PublicChatConversationsView.as_view(),
        name="conversations",
    ),
    re_path(
        rf"^{SLUG}/conversation/$",
        PublicChatConversationView.as_view(),
        name="conversation",
    ),
    re_path(
        rf"^{SLUG}/conversation/messages/$",
        PublicChatMessagesView.as_view(),
        name="messages",
    ),
    re_path(
        rf"^{SLUG}/conversation/stop/$",
        PublicChatStopView.as_view(),
        name="stop",
    ),
    re_path(
        rf"^{SLUG}/widget\.js$",
        PublicChatWidgetScriptView.as_view(),
        name="widget",
    ),
]

stream_urlpatterns = [
    re_path(rf"^{SLUG}/stream/$", PublicChatStreamView.as_view(), name="stream"),
]
