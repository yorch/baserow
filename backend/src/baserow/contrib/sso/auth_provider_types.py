from typing import Any, Dict, Optional

from django.conf import settings
from django.contrib.auth.models import AbstractUser

from requests_oauthlib import OAuth2Session
from rest_framework import serializers

from baserow.contrib.sso.api.errors import (
    ERROR_INVALID_PROVIDER_URL,
    ERROR_SAML_PROVIDER_FOR_DOMAIN_ALREADY_EXISTS,
)
from baserow.contrib.sso.exceptions import (
    InvalidProviderUrl,
    SamlProviderForDomainAlreadyExists,
)
from baserow.contrib.sso.models import (
    FacebookAuthProviderModel,
    GitHubAuthProviderModel,
    GitLabAuthProviderModel,
    GoogleAuthProviderModel,
    OpenIdConnectAuthProviderModel,
    SamlAuthProviderModel,
)
from baserow.contrib.sso.oauth2 import (
    OAuth2FlowMixin,
    OpenIdConnectFlowMixin,
    apply_facebook_fix,
    discover_openid_configuration,
    instance_callback_url,
    instance_login_url,
    parse_facebook_user_info,
    parse_github_user_info,
    parse_gitlab_user_info,
    parse_google_user_info,
)
from baserow.contrib.sso.saml import SamlAuthProviderHandler
from baserow.contrib.sso.serializer_fields import saml_serializer_overrides
from baserow.core.auth_provider.auth_provider_types import AuthProviderType
from baserow.core.auth_provider.types import UserInfo


class OAuth2AuthProviderType(OAuth2FlowMixin, AuthProviderType):
    """
    Base of the instance wide OAuth2 providers. Each lets the user log in with an
    account of an external service.
    """

    allowed_fields = ["name", "client_id", "secret"]
    serializer_field_names = ["name", "client_id", "secret"]

    def get_callback_url(self, instance) -> str:
        return instance_callback_url(instance.id)

    def get_login_options(self, **kwargs) -> Optional[Dict[str, Any]]:
        items = [
            {
                "redirect_url": instance_login_url(provider.id),
                "name": provider.name,
                "type": self.type,
            }
            for provider in self.model_class.objects.filter(enabled=True).order_by("id")
        ]
        if not items:
            return None

        return {
            "type": self.type,
            "items": items,
            "default_redirect_url": (
                items[0]["redirect_url"] if len(items) == 1 else None
            ),
        }

    def get_authorization_endpoint(self, instance) -> str:
        return self.authorization_url

    def get_token_endpoint(self, instance) -> str:
        return self.token_url


class GoogleAuthProviderType(OAuth2AuthProviderType):
    type = "google"
    model_class = GoogleAuthProviderModel
    authorization_url = "https://accounts.google.com/o/oauth2/v2/auth"
    token_url = "https://www.googleapis.com/oauth2/v4/token"
    scope = (
        "openid https://www.googleapis.com/auth/userinfo.email "
        "https://www.googleapis.com/auth/userinfo.profile"
    )

    def parse_user_info(self, instance, oauth_session, token) -> UserInfo:
        return parse_google_user_info(oauth_session)


class FacebookAuthProviderType(OAuth2AuthProviderType):
    type = "facebook"
    model_class = FacebookAuthProviderModel
    authorization_url = "https://www.facebook.com/dialog/oauth"
    token_url = "https://graph.facebook.com/oauth/access_token"
    scope = "email"

    def create_oauth_session(self, instance) -> OAuth2Session:
        return apply_facebook_fix(super().create_oauth_session(instance))

    def parse_user_info(self, instance, oauth_session, token) -> UserInfo:
        return parse_facebook_user_info(oauth_session)


class GitHubAuthProviderType(OAuth2AuthProviderType):
    type = "github"
    model_class = GitHubAuthProviderModel
    authorization_url = "https://github.com/login/oauth/authorize"
    token_url = "https://github.com/login/oauth/access_token"
    scope = "read:user,user:email"

    def parse_user_info(self, instance, oauth_session, token) -> UserInfo:
        return parse_github_user_info(oauth_session, token["access_token"])


class GitLabAuthProviderType(OAuth2AuthProviderType):
    type = "gitlab"
    model_class = GitLabAuthProviderModel
    scope = "read_user"
    guards_configurable_urls = True
    allowed_fields = ["name", "base_url", "client_id", "secret"]
    serializer_field_names = ["name", "base_url", "client_id", "secret"]

    def get_authorization_endpoint(self, instance) -> str:
        return f"{instance.base_url.rstrip('/')}/oauth/authorize"

    def get_token_endpoint(self, instance) -> str:
        return f"{instance.base_url.rstrip('/')}/oauth/token"

    def parse_user_info(self, instance, oauth_session, token) -> UserInfo:
        return parse_gitlab_user_info(oauth_session, instance.base_url)


class OpenIdConnectAuthProviderType(OpenIdConnectFlowMixin, OAuth2AuthProviderType):
    type = "openid_connect"
    model_class = OpenIdConnectAuthProviderModel
    api_exceptions_map = {InvalidProviderUrl: ERROR_INVALID_PROVIDER_URL}

    allowed_fields = [
        "name",
        "base_url",
        "client_id",
        "secret",
        "authorization_url",
        "access_token_url",
        "user_info_url",
        "use_id_token",
        "email_attr_key",
        "first_name_attr_key",
        "last_name_attr_key",
        "issuer",
        "jwks_url",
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
    request_serializer_field_names = allowed_fields
    request_serializer_field_overrides = {
        "authorization_url": serializers.URLField(required=False),
        "access_token_url": serializers.URLField(required=False),
        "user_info_url": serializers.URLField(required=False, allow_blank=True),
        "jwks_url": serializers.URLField(required=False, allow_blank=True),
        "issuer": serializers.CharField(required=False, allow_blank=True),
    }

    def prepare_values(
        self,
        values: Dict[str, Any],
        user: AbstractUser,
        instance: Optional[OpenIdConnectAuthProviderModel] = None,
    ) -> Dict[str, Any]:
        values = super().prepare_values(values, user, instance)
        if values.get("base_url"):
            # Raises `InvalidProviderUrl` when the provider can't be discovered.
            values.update(discover_openid_configuration(values["base_url"]))
        return values


class SamlAuthProviderType(AuthProviderType):
    type = "saml"
    model_class = SamlAuthProviderModel
    api_exceptions_map = {
        SamlProviderForDomainAlreadyExists: ERROR_SAML_PROVIDER_FOR_DOMAIN_ALREADY_EXISTS
    }

    allowed_fields = [
        "metadata",
        "email_attr_key",
        "first_name_attr_key",
        "last_name_attr_key",
    ]
    serializer_field_names = [
        "domain",
        "metadata",
        "is_verified",
        "email_attr_key",
        "first_name_attr_key",
        "last_name_attr_key",
    ]
    request_serializer_field_names = [
        "domain",
        "metadata",
        "email_attr_key",
        "first_name_attr_key",
        "last_name_attr_key",
    ]
    serializer_field_overrides = saml_serializer_overrides(request=False)
    request_serializer_field_overrides = saml_serializer_overrides(request=True)

    @staticmethod
    def get_acs_url() -> str:
        return f"{settings.PUBLIC_BACKEND_URL}/api/sso/saml/acs/"

    @staticmethod
    def get_relay_state_url() -> str:
        return f"{settings.PUBLIC_WEB_FRONTEND_URL}/all-workspaces"

    def prepare_values(
        self,
        values: Dict[str, Any],
        user: AbstractUser,
        instance: Optional[SamlAuthProviderModel] = None,
    ) -> Dict[str, Any]:
        values = super().prepare_values(values, user, instance)

        domain = values.get("domain")
        if domain:
            queryset = SamlAuthProviderModel.objects.filter(domain=domain)
            if instance is not None:
                queryset = queryset.exclude(id=instance.id)
            if queryset.exists():
                raise SamlProviderForDomainAlreadyExists()
        return values

    def get_login_options(self, **kwargs) -> Optional[Dict[str, Any]]:
        from baserow.contrib.sso.api.sso.utils import get_saml_login_page_url

        enabled_count = SamlAuthProviderModel.objects.filter(enabled=True).count()
        if enabled_count == 0:
            return None

        return {
            "type": self.type,
            "domain_required": enabled_count > 1,
            "default_redirect_url": (
                f"{settings.PUBLIC_BACKEND_URL}/api/sso/saml/login/"
                if enabled_count == 1
                else get_saml_login_page_url()
            ),
        }

    def export_serialized(self) -> Dict[str, Any]:
        serialized = super().export_serialized()
        serialized["relay_state_url"] = self.get_relay_state_url()
        serialized["acs_url"] = self.get_acs_url()
        return serialized

    def get_handler(self) -> SamlAuthProviderHandler:
        return SamlAuthProviderHandler()
