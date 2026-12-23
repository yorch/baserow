from contextlib import contextmanager
from typing import Any, Dict, Optional
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import AbstractUser
from django.urls import include, path

from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, ErrorDetail
from rest_framework.exceptions import ValidationError as DRFValidationError

from baserow.contrib.database.fields.exceptions import FieldDoesNotExist
from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.fields.registries import field_type_registry
from baserow.contrib.sso.exceptions import InvalidProviderUrl
from baserow.contrib.sso.models import (
    LocalBaserowPasswordAppAuthProvider,
    OpenIdConnectAppAuthProviderModel,
    SamlAppAuthProviderModel,
)
from baserow.contrib.sso.oauth2 import (
    OpenIdConnectFlowMixin,
    discover_openid_configuration,
)
from baserow.contrib.sso.serializer_fields import saml_serializer_overrides
from baserow.contrib.sso.utils import get_standardized_url
from baserow.core.app_auth_providers.auth_provider_types import AppAuthProviderType
from baserow.core.app_auth_providers.types import AppAuthProviderTypeDict
from baserow.core.auth_provider.validators import validate_domain
from baserow.core.user_sources.exceptions import UserSourceImproperlyConfigured

# Hashing takes time. Checking a password against this when the user doesn't exist
# makes both ways of failing take about as long.
_DUMMY_HASH = None


def _field_error(key: str, message: str, code: str) -> DRFValidationError:
    """
    Provider values are validated when a user source is created or updated, which
    reports the errors of the providers one by one. Hence a DRF validation error.
    """

    return DRFValidationError({key: [ErrorDetail(message, code=code)]})


class LocalBaserowPasswordAppAuthProviderType(AppAuthProviderType):
    """
    Lets the users of a Local Baserow user source log in with their email address and
    a password stored in a password field of the user table.
    """

    type = "local_baserow_password"
    model_class = LocalBaserowPasswordAppAuthProvider
    compatible_user_source_types = ["local_baserow"]

    class SerializedDict(AppAuthProviderTypeDict):
        password_field_id: Optional[int]

    allowed_fields = ["password_field"]
    serializer_field_names = ["password_field_id", "is_configured"]
    public_serializer_field_names = ["is_configured"]
    request_serializer_field_names = ["password_field_id"]
    serializer_field_overrides = {
        "password_field_id": serializers.IntegerField(
            required=False,
            allow_null=True,
            help_text="The id of the password field of the user table.",
        ),
        "is_configured": serializers.BooleanField(
            read_only=True,
            help_text="Whether the password field has been selected.",
        ),
    }
    # The public serializer only exposes `is_configured`, so it must not declare
    # the fields that are left out of `public_serializer_field_names`.
    public_serializer_field_overrides = {
        "is_configured": serializers.BooleanField(
            read_only=True,
            help_text="Whether the password field has been selected.",
        ),
    }
    request_serializer_field_overrides = {
        "password_field_id": serializers.IntegerField(
            required=False,
            allow_null=True,
            help_text="The id of the password field of the user table.",
        ),
    }

    def can_create_new_providers(self, **values) -> bool:
        # Only one password provider is allowed per user source.
        user_source = values.get("user_source")
        if user_source is None:
            return True
        return not self.model_class.objects.filter(user_source=user_source).exists()

    def is_configured(self, instance: LocalBaserowPasswordAppAuthProvider) -> bool:
        return instance.password_field_id is not None

    def prepare_values(
        self,
        values: Dict[str, Any],
        user: AbstractUser,
        instance: Optional[LocalBaserowPasswordAppAuthProvider] = None,
    ) -> Dict[str, Any]:
        values = super().prepare_values(values, user, instance)

        if "password_field_id" in values:
            field_id = values.pop("password_field_id")
            user_source = values.get("user_source") or (
                instance.user_source if instance else None
            )
            values["password_field"] = self._get_password_field(user_source, field_id)

        return values

    def _get_password_field(self, user_source, field_id: Optional[int]):
        if field_id is None:
            return None

        table_id = getattr(
            user_source.specific if user_source else None, "table_id", None
        )
        if table_id is None:
            raise _field_error(
                "password_field_id",
                "Please select a table before selecting this field.",
                "missing_table",
            )

        try:
            field = FieldHandler().get_field(field_id)
        except FieldDoesNotExist:
            raise _field_error(
                "password_field_id", "The provided Id doesn't exist.", "invalid_field"
            )

        if field.table_id != table_id:
            raise _field_error(
                "password_field_id",
                f"The field with ID {field_id} is not related to the given table.",
                "invalid_field",
            )

        if field_type_registry.get_by_model(field.specific_class).type != "password":
            raise _field_error(
                "password_field_id",
                "This field type can't be used as password.",
                "invalid_field",
            )
        return field

    def after_user_source_update(self, user, instance, user_source):
        # The password field of the previous table can't be used with the new one.
        if (
            instance.password_field_id
            and instance.password_field.table_id != user_source.table_id
        ):
            instance.password_field = None
            instance.save(update_fields=["password_field"])

    def export_prepared_values(self, instance) -> dict:
        return {
            "domain": instance.domain,
            "enabled": instance.enabled,
            "password_field_id": instance.password_field_id,
        }

    def deserialize_property(
        self,
        prop_name,
        value,
        id_mapping,
        files_zip=None,
        storage=None,
        cache=None,
        **kwargs,
    ):
        if (
            prop_name == "password_field_id"
            and value is not None
            and "database_fields" in id_mapping
        ):
            config = kwargs.get("import_export_config")
            unmapped = (
                value if getattr(config, "keeps_unmapped_references", False) else None
            )
            return id_mapping["database_fields"].get(value, unmapped)

        return super().deserialize_property(
            prop_name,
            value,
            id_mapping,
            files_zip=files_zip,
            storage=storage,
            cache=cache,
            **kwargs,
        )

    def get_user_model_field_ids(self, instance) -> list[int]:
        """
        :return: The field ids needed on the user model to check passwords.
        """

        return [instance.password_field_id] if instance.password_field_id else []

    def authenticate(
        self, instance: LocalBaserowPasswordAppAuthProvider, email, password
    ):
        """
        :raises AuthenticationFailed: When the credentials aren't valid.
        :raises UserSourceImproperlyConfigured: When the users can't be read.
        :return: The user of the user source with the given credentials.
        """

        global _DUMMY_HASH

        user_source = instance.user_source.specific
        user_source_type = user_source.get_type()

        if user_source_type._get_reader(user_source) is None:
            raise UserSourceImproperlyConfigured("The user source can't be read.")

        model = user_source_type.get_user_model(user_source, with_password=True)
        row = (
            model.objects.filter(
                **{f"field_{user_source.email_field_id}__iexact": email or ""}
            )
            .order_by("id")
            .first()
        )

        stored = (
            getattr(row, f"field_{instance.password_field_id}", None) if row else None
        )
        if not stored:
            if _DUMMY_HASH is None:
                _DUMMY_HASH = make_password("baserow-dummy-password")
            check_password(password or "", _DUMMY_HASH)
            raise AuthenticationFailed(
                "Your credentials are invalid.", "invalid_credentials"
            )

        if not check_password(password or "", stored):
            raise AuthenticationFailed(
                "Your credentials are invalid.", "invalid_credentials"
            )

        return user_source_type._build_user(user_source, row)

    def get_or_create_user_and_sign_in(self, auth_provider, user_info):
        # The password provider never signs in through an identity provider.
        return None

    def get_pytest_params(self, pytest_data_fixture) -> dict[str, Any]:
        return {"domain": None, "enabled": True, "password_field_id": None}


class SamlAppAuthProviderType(AppAuthProviderType):
    """
    SAML single sign on for the users of an application's user source.
    """

    type = "saml"
    model_class = SamlAppAuthProviderModel
    compatible_user_source_types = ["local_baserow"]
    callback_token_query_param_prefix = "user_source_saml_token__"
    callback_error_query_param_prefix = "saml_error__"

    class SerializedDict(AppAuthProviderTypeDict):
        metadata: str
        is_verified: bool
        email_attr_key: str
        first_name_attr_key: str
        last_name_attr_key: str

    sensitive_fields = ["metadata", "is_verified"]
    allowed_fields = [
        "metadata",
        "email_attr_key",
        "first_name_attr_key",
        "last_name_attr_key",
    ]
    serializer_field_names = [
        "metadata",
        "is_verified",
        "email_attr_key",
        "first_name_attr_key",
        "last_name_attr_key",
    ]
    public_serializer_field_names = []
    request_serializer_field_names = [
        "domain",
        "metadata",
        "email_attr_key",
        "first_name_attr_key",
        "last_name_attr_key",
    ]

    serializer_field_overrides = saml_serializer_overrides(request=False)
    public_serializer_field_overrides = {}
    request_serializer_field_overrides = {
        **saml_serializer_overrides(request=True),
        # An application with a single provider doesn't need a domain.
        "domain": serializers.CharField(
            required=False,
            allow_null=True,
            validators=[validate_domain],
            help_text="The email domain the provider is used for.",
        ),
    }

    def prepare_values(
        self,
        values: Dict[str, Any],
        user: AbstractUser,
        instance: Optional[SamlAppAuthProviderModel] = None,
    ) -> Dict[str, Any]:
        values = super().prepare_values(values, user, instance)

        domain = values.get("domain")
        user_source = values.get("user_source") or (
            instance.user_source if instance else None
        )
        if domain and user_source is not None:
            queryset = self.model_class.objects.filter(
                user_source=user_source, domain=domain
            )
            if instance is not None:
                queryset = queryset.exclude(id=instance.id)
            if queryset.exists():
                raise _field_error(
                    "domain",
                    "You cannot have two SAML providers with the same domain, "
                    "please choose a unique domain for each SAML provider.",
                    "duplicate_domain",
                )
        return values

    def deserialize_property(
        self,
        prop_name,
        value,
        id_mapping,
        files_zip=None,
        storage=None,
        cache=None,
        **kwargs,
    ):
        if prop_name == "metadata" and value is None:
            return ""
        if prop_name == "is_verified" and value is None:
            return False
        return super().deserialize_property(
            prop_name,
            value,
            id_mapping,
            files_zip=files_zip,
            storage=storage,
            cache=cache,
            **kwargs,
        )

    def get_api_urls(self):
        from baserow.contrib.sso.api.sso import app_saml_urls

        return [
            path("user-source/", include(app_saml_urls, namespace="sso_saml")),
        ]

    def get_pytest_params(self, pytest_data_fixture) -> dict[str, Any]:
        return {
            "domain": "example.com",
            "enabled": True,
            "metadata": "",
            "is_verified": False,
            "email_attr_key": "user.email",
            "first_name_attr_key": "user.first_name",
            "last_name_attr_key": "user.last_name",
        }


class OpenIdConnectAppAuthProviderType(OpenIdConnectFlowMixin, AppAuthProviderType):
    """
    OpenID Connect single sign on for the users of an application's user source.
    """

    type = "openid_connect"
    model_class = OpenIdConnectAppAuthProviderModel
    compatible_user_source_types = ["local_baserow"]
    callback_token_query_param_prefix = "user_source_oidc_token__"
    callback_error_query_param_prefix = "oidc_error__"

    class SerializedDict(AppAuthProviderTypeDict):
        name: str
        base_url: str
        client_id: str
        secret: str
        authorization_url: str
        access_token_url: str
        user_info_url: str
        jwks_url: str
        issuer: str
        use_id_token: bool
        email_attr_key: str
        first_name_attr_key: str
        last_name_attr_key: str

    sensitive_fields = ["secret"]
    allowed_fields = [
        "name",
        "base_url",
        "client_id",
        "secret",
        "authorization_url",
        "access_token_url",
        "user_info_url",
        "jwks_url",
        "issuer",
        "use_id_token",
        "email_attr_key",
        "first_name_attr_key",
        "last_name_attr_key",
    ]
    serializer_field_names = [
        "name",
        "base_url",
        "client_id",
        "secret",
        "use_id_token",
        "email_attr_key",
        "first_name_attr_key",
        "last_name_attr_key",
    ]
    public_serializer_field_names = ["name", "base_url"]
    request_serializer_field_names = allowed_fields
    request_serializer_field_overrides = {
        "authorization_url": serializers.URLField(required=False),
        "access_token_url": serializers.URLField(required=False),
        "user_info_url": serializers.URLField(required=False, allow_blank=True),
        "jwks_url": serializers.URLField(required=False, allow_blank=True),
        "issuer": serializers.CharField(required=False, allow_blank=True),
    }

    def get_callback_url(self, instance) -> str:
        return (
            f"{settings.PUBLIC_BACKEND_URL}/api/user-source/"
            f"{instance.user_source.uid}/sso/oauth2/openid_connect/callback/"
        )

    def prepare_values(
        self,
        values: Dict[str, Any],
        user: AbstractUser,
        instance: Optional[OpenIdConnectAppAuthProviderModel] = None,
    ) -> Dict[str, Any]:
        values = super().prepare_values(values, user, instance)

        if "base_url" in values:
            user_source = values.get("user_source") or (
                instance.user_source if instance else None
            )
            base_url = get_standardized_url(values["base_url"])
            values["base_url"] = base_url

            if user_source is not None:
                queryset = self.model_class.objects.filter(user_source=user_source)
                if instance is not None:
                    queryset = queryset.exclude(id=instance.id)
                if any(
                    get_standardized_url(other) == base_url
                    for other in queryset.values_list("base_url", flat=True)
                ):
                    raise _field_error(
                        "base_url",
                        "You cannot have two OIDC providers with the same base_url, "
                        "please choose a unique URL for each OIDC provider.",
                        "duplicate_url",
                    )

            try:
                values.update(discover_openid_configuration(base_url))
            except InvalidProviderUrl:
                raise _field_error(
                    "base_url",
                    "The specified URL doesn't point to a valid provider of the "
                    "provider type.",
                    "invalid_url",
                )
        return values

    def deserialize_property(
        self,
        prop_name,
        value,
        id_mapping,
        files_zip=None,
        storage=None,
        cache=None,
        **kwargs,
    ):
        if prop_name == "secret" and value is None:
            return ""
        return super().deserialize_property(
            prop_name,
            value,
            id_mapping,
            files_zip=files_zip,
            storage=storage,
            cache=cache,
            **kwargs,
        )

    def get_api_urls(self):
        from baserow.contrib.sso.api.sso import app_oidc_urls

        return [
            path(
                "user-source/",
                include(app_oidc_urls, namespace="sso_oauth2_openid_connect"),
            ),
        ]

    def get_pytest_params(self, pytest_data_fixture) -> dict[str, Any]:
        return {
            "domain": None,
            "enabled": True,
            "name": "Test provider",
            "base_url": "http://example.com",
            "client_id": "client-id",
            "secret": "secret",
            "authorization_url": "http://example.com/authorize",
            "access_token_url": "http://example.com/token",
            "user_info_url": "http://example.com/userinfo",
            "jwks_url": "",
            "issuer": "",
            "use_id_token": False,
            "email_attr_key": "email",
            "first_name_attr_key": "name",
            "last_name_attr_key": "",
        }

    @contextmanager
    def apply_patch_pytest(self):
        configuration = {
            "authorization_url": "http://example.com/authorize",
            "access_token_url": "http://example.com/token",
            "user_info_url": "http://example.com/userinfo",
            "jwks_url": "",
            "issuer": "",
        }
        with patch(
            "baserow.contrib.sso.app_auth_provider_types.discover_openid_configuration",
            return_value=configuration,
        ):
            yield
