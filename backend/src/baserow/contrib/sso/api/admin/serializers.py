from django.utils.functional import lazy

from rest_framework import serializers

from baserow.core.auth_provider.models import AuthProviderModel
from baserow.core.auth_provider.validators import validate_domain
from baserow.core.registries import auth_provider_type_registry


class CreateAuthProviderSerializer(serializers.ModelSerializer):
    type = serializers.ChoiceField(
        choices=lazy(auth_provider_type_registry.get_types, list)(),
        required=True,
        help_text="The type of the authentication provider.",
    )
    domain = serializers.CharField(
        validators=[validate_domain],
        required=False,
        allow_null=True,
        help_text=AuthProviderModel._meta.get_field("domain").help_text,
    )
    enabled = serializers.BooleanField(
        required=False,
        help_text="Whether the provider is enabled or not.",
    )

    class Meta:
        model = AuthProviderModel
        fields = ("type", "domain", "enabled")


class UpdateAuthProviderSerializer(serializers.ModelSerializer):
    domain = serializers.CharField(
        validators=[validate_domain],
        required=False,
        allow_null=True,
        help_text=AuthProviderModel._meta.get_field("domain").help_text,
    )
    enabled = serializers.BooleanField(
        required=False,
        help_text="Whether the provider is enabled or not.",
    )

    class Meta:
        model = AuthProviderModel
        fields = ("domain", "enabled")


class NextAuthProviderIdSerializer(serializers.Serializer):
    next_provider_id = serializers.IntegerField(
        help_text="The id the next created provider will most likely get."
    )
