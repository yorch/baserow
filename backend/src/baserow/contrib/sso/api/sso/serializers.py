from urllib.parse import urlparse

from rest_framework import serializers

from baserow.api.user.serializers import NormalizedEmailField
from baserow.api.user.validators import language_validation


class RelativeUrlField(serializers.CharField):
    """
    Accepts relative URLs only. An absolute one is dropped, so a login request can't
    ask to be sent to another site.
    """

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        parsed = urlparse(value)
        if parsed.scheme or parsed.netloc or value.startswith("//"):
            return None
        return value


class BaseSsoLoginRequestSerializer(serializers.Serializer):
    email = NormalizedEmailField(
        required=False,
        help_text="The email address of the user that wants to log in. It's used "
        "to find the identity provider of its domain.",
    )
    original = RelativeUrlField(
        required=False,
        allow_null=True,
        allow_blank=True,
        help_text="The relative frontend URL the user is sent to after the login.",
    )
    language = serializers.CharField(
        required=False,
        min_length=2,
        max_length=10,
        validators=[language_validation],
        help_text="An ISO 639 language code of the user.",
    )

    def to_internal_value(self, data):
        validated = super().to_internal_value(data)
        return {key: value for key, value in validated.items() if value is not None}


class SsoLoginRequestSerializer(BaseSsoLoginRequestSerializer):
    workspace_invitation_token = serializers.CharField(
        required=False,
        help_text="The token of a workspace invitation to accept after the login.",
    )
    workspace_invitation_link_slug = serializers.CharField(
        required=False,
        help_text="The slug of a workspace invitation link to sign up with.",
    )


class SamlLoginUrlResponseSerializer(serializers.Serializer):
    redirect_url = serializers.CharField(
        help_text="The URL that redirects to the identity provider."
    )
