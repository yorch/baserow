from django.utils.translation import gettext_lazy as _

from rest_framework import serializers

from baserow.core.prosemirror.utils import is_valid_prosemirror_document

from ..constants import ALL_ROW_COMMENT_NOTIFICATION_MODES
from ..models import RowComment


class RowCommentSerializer(serializers.ModelSerializer):
    user_id = serializers.SerializerMethodField(help_text="The id of the author.")
    user_type = serializers.SerializerMethodField(
        help_text="The type of the author, `human` or `identity`."
    )
    first_name = serializers.SerializerMethodField(
        help_text="The first name of the author."
    )
    message = serializers.SerializerMethodField(
        help_text="The ProseMirror document, null when the comment is trashed."
    )
    edited = serializers.SerializerMethodField(
        help_text="Whether the comment was changed after it was posted."
    )

    class Meta:
        model = RowComment
        fields = (
            "id",
            "user_id",
            "user_type",
            "first_name",
            "table_id",
            "row_id",
            "message",
            "created_on",
            "updated_on",
            "edited",
            "trashed",
        )
        read_only_fields = fields

    def get_user_id(self, instance):
        return instance.user_id

    def get_user_type(self, instance):
        if instance.user is None:
            return None
        return instance.user.profile.user_type

    def get_first_name(self, instance):
        return instance.user.first_name if instance.user else None

    def get_message(self, instance):
        return None if instance.trashed else instance.message

    def get_edited(self, instance):
        return instance.updated_on > instance.created_on


class RowCommentCreateSerializer(serializers.Serializer):
    message = serializers.JSONField(
        help_text="The comment as a ProseMirror document, see "
        "https://prosemirror.net/docs/ref/#model.Node.toJSON."
    )

    def validate_message(self, value):
        if not isinstance(value, dict) or not is_valid_prosemirror_document(value):
            raise serializers.ValidationError(
                _("The message must be a valid ProseMirror JSON document."),
                code="invalid",
            )
        return value


class RowCommentUpdateSerializer(RowCommentCreateSerializer):
    """Like the create serializer, but still reads the legacy `comment` key."""

    message = serializers.JSONField(required=False)
    comment = serializers.JSONField(required=False, write_only=True)

    def validate(self, attrs):
        message = attrs.get("message", attrs.get("comment"))
        if message is None:
            raise serializers.ValidationError(
                {"message": _("This field is required.")}, code="required"
            )
        return {"message": self.validate_message(message)}


class RowCommentsNotificationModeSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(
        choices=ALL_ROW_COMMENT_NOTIFICATION_MODES,
        help_text="`all` notifies about every comment on the row, `mentions` only "
        "when you are mentioned.",
    )
