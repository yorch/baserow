from rest_framework import serializers

from baserow.contrib.assistant.constants import MESSAGE_MAX_LENGTH, TAB_ID_MAX_LENGTH
from baserow.contrib.assistant.models import AssistantChat


class _NamedSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField(allow_blank=True, required=False, default="")


class _StringIdNamedSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField(allow_blank=True, required=False, default="")


class _ViewSerializer(_NamedSerializer):
    type = serializers.CharField(required=False, default="")


class _ElementSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    type = serializers.CharField(required=False, default="")
    data_source_id = serializers.IntegerField(required=False, allow_null=True)


class UIContextSerializer(serializers.Serializer):
    """What the user looks at. The workspace is the only required part."""

    workspace = _NamedSerializer()
    database = _StringIdNamedSerializer(required=False)
    table = _NamedSerializer(required=False)
    view = _ViewSerializer(required=False)
    application = _StringIdNamedSerializer(required=False)
    page = _StringIdNamedSerializer(required=False)
    element = _ElementSerializer(required=False)
    automation = _StringIdNamedSerializer(required=False)
    workflow = _StringIdNamedSerializer(required=False)
    dashboard = _StringIdNamedSerializer(required=False)
    agent = _StringIdNamedSerializer(required=False)
    timezone = serializers.CharField(required=False, default="UTC", max_length=64)


class AssistantChatSerializer(serializers.ModelSerializer):
    chat_id = serializers.IntegerField(source="id")
    user_id = serializers.IntegerField()
    workspace_id = serializers.IntegerField()

    class Meta:
        model = AssistantChat
        fields = (
            "uuid",
            "chat_id",
            "user_id",
            "workspace_id",
            "title",
            "created_on",
            "updated_on",
        )


class SendMessageSerializer(serializers.Serializer):
    content = serializers.CharField(max_length=MESSAGE_MAX_LENGTH)
    ui_context = UIContextSerializer()
    tab_id = serializers.CharField(
        max_length=TAB_ID_MAX_LENGTH, required=False, allow_blank=True, default=""
    )


class ChatRunSnapshotSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    run_type = serializers.CharField()
    chat_id = serializers.IntegerField()
    status = serializers.CharField()
    error_code = serializers.CharField(allow_blank=True)
    cancel_requested_at = serializers.DateTimeField(allow_null=True)
    message = serializers.JSONField(allow_null=True)
    human_message_id = serializers.IntegerField(allow_null=True)


class SendMessageResponseSerializer(serializers.Serializer):
    run = ChatRunSnapshotSerializer()
    human_message = serializers.JSONField()


class ChatMessagesSerializer(serializers.Serializer):
    chat_id = serializers.IntegerField()
    chat_title = serializers.CharField(allow_blank=True)
    messages = serializers.ListField(child=serializers.JSONField())
    active_run = ChatRunSnapshotSerializer(allow_null=True)
    latest_run = ChatRunSnapshotSerializer(allow_null=True)


class FeedbackSerializer(serializers.Serializer):
    sentiment = serializers.ChoiceField(choices=["LIKE", "DISLIKE"], allow_null=True)
    feedback = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, max_length=10_000
    )
