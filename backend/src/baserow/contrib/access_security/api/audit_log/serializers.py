from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from baserow.contrib.access_security.audit_log.rendering import (
    render_description,
    render_type,
)
from baserow.core.action.registries import action_type_registry
from baserow.core.registries import subject_type_registry


class AuditLogQuerySerializer(serializers.Serializer):
    sorts = serializers.ChoiceField(
        choices=["timestamp", "-timestamp"], required=False, default="-timestamp"
    )
    user_id = serializers.IntegerField(
        min_value=1, required=False, help_text="Deprecated, use actor_id."
    )
    actor_id = serializers.IntegerField(min_value=1, required=False)
    actor_type = serializers.CharField(required=False)
    workspace_id = serializers.IntegerField(min_value=1, required=False)
    action_type = serializers.CharField(required=False)
    from_timestamp = serializers.DateTimeField(required=False)
    to_timestamp = serializers.DateTimeField(required=False)

    def validate_actor_type(self, value):
        if value not in subject_type_registry.get_types():
            raise serializers.ValidationError(f'"{value}" is not a valid choice.')
        return value

    def validate_action_type(self, value):
        if value not in action_type_registry.get_types():
            raise serializers.ValidationError(f'"{value}" is not a valid choice.')
        return value

    def validate(self, attrs):
        if "user_id" in attrs:
            attrs["actor_id"] = attrs.pop("user_id")
            attrs["actor_type"] = "auth.User"
        if "actor_id" in attrs and "actor_type" not in attrs:
            raise serializers.ValidationError(
                {"actor_type": "This field is required when actor_id is provided."}
            )
        return attrs


class ActorsQuerySerializer(serializers.Serializer):
    workspace_id = serializers.IntegerField(min_value=1, required=False)
    search = serializers.CharField(required=False, allow_blank=True, default="")


class ActionTypesQuerySerializer(serializers.Serializer):
    workspace_id = serializers.IntegerField(min_value=1, required=False)
    search = serializers.CharField(required=False, allow_blank=True, default="")


class ActorSerializer(serializers.Serializer):
    user_type = serializers.CharField(source="actor_user_type", allow_null=True)
    id = serializers.IntegerField(source="actor_id", allow_null=True)
    type = serializers.CharField(source="actor_type")
    name = serializers.CharField(source="actor_name", allow_null=True)


class AuditLogEntrySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    action_type = serializers.CharField()
    user = serializers.SerializerMethodField()
    actor = ActorSerializer(source="*")
    workspace = serializers.SerializerMethodField()
    type = serializers.SerializerMethodField()
    description = serializers.SerializerMethodField()
    timestamp = serializers.DateTimeField(source="action_timestamp")
    ip_address = serializers.IPAddressField(allow_null=True)

    @extend_schema_field(OpenApiTypes.STR)
    def get_user(self, entry) -> str:
        return f"{entry.actor_name} ({entry.actor_id})" if entry.actor_id else ""

    @extend_schema_field(OpenApiTypes.STR)
    def get_workspace(self, entry) -> str:
        if entry.workspace_id is None:
            return ""
        return f"{entry.workspace_name} ({entry.workspace_id})"

    @extend_schema_field(OpenApiTypes.STR)
    def get_type(self, entry) -> str:
        return render_type(entry)

    @extend_schema_field(OpenApiTypes.STR)
    def get_description(self, entry) -> str:
        return render_description(entry)


class ActorOptionSerializer(serializers.Serializer):
    id = serializers.SerializerMethodField()
    actor_id = serializers.IntegerField(source="subject_id")
    actor_type = serializers.CharField(source="subject_type")
    user_type = serializers.CharField(source="subject_user_type", allow_null=True)
    value = serializers.CharField(source="subject_label")

    @extend_schema_field(OpenApiTypes.STR)
    def get_id(self, option) -> str:
        return f"{option['subject_type']}:{option['subject_id']}"


class ActionTypeOptionSerializer(serializers.Serializer):
    id = serializers.CharField()
    value = serializers.CharField()
