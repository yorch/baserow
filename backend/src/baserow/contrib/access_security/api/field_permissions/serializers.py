from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from baserow.contrib.access_security.field_permissions.constants import (
    ALL_ROLES,
    SUBJECT_TYPES,
)
from baserow.core.registries import subject_type_registry


class SubjectInputSerializer(serializers.Serializer):
    subject_id = serializers.IntegerField(min_value=1)
    subject_type = serializers.ChoiceField(choices=sorted(SUBJECT_TYPES))


class UpdateFieldPermissionsSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=ALL_ROLES)
    allow_in_forms = serializers.BooleanField(default=False)
    subjects = SubjectInputSerializer(many=True, required=False)

    def validate(self, attrs):
        subjects = attrs.get("subjects")
        if subjects is not None and attrs["role"] != "CUSTOM":
            raise serializers.ValidationError(
                {"subjects": "Subjects can only be set when the role is CUSTOM."}
            )
        if subjects:
            pairs = {(s["subject_type"], s["subject_id"]) for s in subjects}
            if len(pairs) != len(subjects):
                raise serializers.ValidationError(
                    {"subjects": "The same subject cannot be included more than once."}
                )
        return attrs


class SubjectSerializer(serializers.Serializer):
    subject_id = serializers.IntegerField()
    subject_type = serializers.CharField()
    subject = serializers.SerializerMethodField()

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_subject(self, instance):
        return subject_type_registry.get_serializer(instance["subject"]).data


class FieldPermissionsSerializer(serializers.Serializer):
    field_id = serializers.IntegerField(source="field.id")
    role = serializers.ChoiceField(choices=ALL_ROLES)
    allow_in_forms = serializers.BooleanField()
    can_write_values = serializers.BooleanField(required=False)
    subjects = SubjectSerializer(many=True)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if "can_write_values" not in instance:
            data.pop("can_write_values", None)
        return data


class SubjectOptionSerializer(serializers.Serializer):
    user_type = serializers.CharField(
        source="subject_user_type", allow_null=True, read_only=True
    )
    subject_id = serializers.IntegerField(read_only=True)
    subject_type = serializers.CharField(read_only=True)
    name = serializers.CharField(source="subject_name", read_only=True)
    email = serializers.CharField(
        source="subject_email", allow_null=True, read_only=True
    )
    subject_count = serializers.IntegerField(allow_null=True, read_only=True)
