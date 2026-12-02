from django.contrib.auth import get_user_model

from rest_framework import serializers

from baserow.core.subjects import UserSubjectType

from ..constants import CAPABILITIES, ROLES

User = get_user_model()
SUBJECT_TYPE = UserSubjectType.type


class ParticipationSubjectSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    email = serializers.EmailField()


class ParticipationSubjectRequestSerializer(serializers.Serializer):
    subject_type = serializers.ChoiceField(
        choices=[SUBJECT_TYPE], help_text="Only people can be named."
    )
    subject_id = serializers.IntegerField(min_value=1)


class ParticipationSubjectResponseSerializer(serializers.Serializer):
    subject_type = serializers.CharField()
    subject_id = serializers.IntegerField()
    subject = ParticipationSubjectSerializer()


def serialize_subjects(users: list) -> list[dict]:
    """
    :param users: People a rule names or can name.
    :return: Each as a subject of the API.
    """

    return [
        {
            "subject_type": SUBJECT_TYPE,
            "subject_id": user.id,
            "subject": {"id": user.id, "name": user.first_name, "email": user.email},
        }
        for user in users
    ]


class ParticipationRuleSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=list(ROLES))
    subjects = ParticipationSubjectResponseSerializer(many=True)


class ParticipationSerializer(serializers.Serializer):
    chat = ParticipationRuleSerializer(help_text="Who may chat with the agent.")
    approve = ParticipationRuleSerializer(
        help_text="Who may approve the tool calls that ask first."
    )
    # `continue` is a keyword, so it is added below.


ParticipationSerializer._declared_fields["continue"] = ParticipationRuleSerializer(
    help_text="Who may continue the conversations its triggers started."
)


def serialize_participation(described: dict) -> dict:
    """
    :param described: `AgentParticipationService.describe`.
    :return: The response of the API.
    """

    return {
        capability: {
            "role": described[capability]["role"],
            "subjects": serialize_subjects(described[capability]["users"]),
        }
        for capability in CAPABILITIES
    }


class UpdateParticipationRuleSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=list(ROLES))
    subjects = ParticipationSubjectRequestSerializer(
        many=True, required=False, default=list
    )


class ParticipationOptionsQuerySerializer(serializers.Serializer):
    search = serializers.CharField(
        required=False, allow_blank=True, default="", help_text="Filters by name."
    )
    exclude_user_ids = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        help_text="Comma separated ids of people to leave out.",
    )

    def validate_exclude_user_ids(self, value: str) -> list[int]:
        try:
            return [int(part) for part in value.split(",") if part.strip()]
        except ValueError:
            raise serializers.ValidationError("Use comma separated numbers.")
