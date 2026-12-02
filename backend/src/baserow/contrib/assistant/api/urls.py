from django.urls import path

from .views import (
    AssistantChatMessagesView,
    AssistantChatsView,
    AssistantMessageFeedbackView,
)

app_name = "baserow.contrib.assistant.api"

urlpatterns = [
    path("chat/", AssistantChatsView.as_view(), name="chats"),
    path(
        "chat/<uuid:chat_uuid>/messages/",
        AssistantChatMessagesView.as_view(),
        name="messages",
    ),
    path(
        "chat/<uuid:chat_uuid>/cancel/",
        AssistantChatMessagesView.as_view(),
        name="cancel",
    ),
    path(
        "messages/<int:message_id>/feedback/",
        AssistantMessageFeedbackView.as_view(),
        name="feedback",
    ),
]
