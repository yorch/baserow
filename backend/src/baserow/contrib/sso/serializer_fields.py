from typing import Any, Dict

from rest_framework import serializers

from baserow.contrib.sso.saml import is_valid_metadata
from baserow.core.auth_provider.validators import validate_domain


def validate_saml_metadata(value: str) -> str:
    if not is_valid_metadata(value):
        raise serializers.ValidationError(
            "The metadata is not valid according to the XML schema.",
            code="invalid_metadata",
        )
    return value


def saml_serializer_overrides(request: bool) -> Dict[str, Any]:
    """
    :param request: Whether the fields are used to validate a request instead of
        to represent a provider.
    :return: The serializer fields shared by the SAML provider types.
    """

    if not request:
        return {
            "is_verified": serializers.BooleanField(
                read_only=True,
                help_text="Whether a user has logged in with this provider.",
            ),
        }

    return {
        "domain": serializers.CharField(
            required=True,
            validators=[validate_domain],
            help_text="The email domain the provider is used for.",
        ),
        "metadata": serializers.CharField(
            required=True,
            trim_whitespace=False,
            validators=[validate_saml_metadata],
            help_text="The XML metadata of the identity provider.",
        ),
        "email_attr_key": serializers.CharField(
            required=False, allow_blank=True, max_length=32
        ),
        "first_name_attr_key": serializers.CharField(
            required=False, allow_blank=True, max_length=32
        ),
        "last_name_attr_key": serializers.CharField(
            required=False, allow_blank=True, max_length=32
        ),
    }
