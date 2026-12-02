from django.db import models

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.table.models import Table
from baserow.core.app_auth_providers.models import AppAuthProvider
from baserow.core.auth_provider.models import AuthProviderModel
from baserow.core.user_sources.models import UserSource


class OAuth2ClientMixin(models.Model):
    """
    The fields shared by the OAuth2 providers that are configured with a client id
    and a secret.
    """

    name = models.CharField(
        max_length=255, help_text="Human readable name to display to the user."
    )
    client_id = models.CharField(
        max_length=191, help_text="App ID, or consumer key provided by the provider."
    )
    secret = models.CharField(
        max_length=191,
        help_text="API secret, client secret, or consumer secret provided by the "
        "provider.",
    )

    class Meta:
        abstract = True


class OIDCMixin(models.Model):
    """
    The fields describing an OpenID Connect identity provider. It's shared by the
    instance wide provider and the one of an application.
    """

    name = models.CharField(
        max_length=255, help_text="Human readable name to display to the user."
    )
    base_url = models.URLField(help_text="The base URL of the OpenID Connect provider.")
    client_id = models.CharField(
        max_length=191, help_text="App ID, or consumer key provided by the provider."
    )
    secret = models.CharField(
        max_length=191,
        help_text="API secret, client secret, or consumer secret provided by the "
        "provider.",
    )
    authorization_url = models.URLField(
        help_text="The authorization URL of the provider, found by discovery."
    )
    access_token_url = models.URLField(
        help_text="The access token URL of the provider, found by discovery."
    )
    user_info_url = models.URLField(
        help_text="The user info URL of the provider, found by discovery."
    )
    jwks_url = models.URLField(
        default="",
        db_default="",
        blank=True,
        help_text="The URL of the keys the id token is signed with.",
    )
    issuer = models.URLField(
        default="",
        db_default="",
        blank=True,
        help_text="The issuer the id token must have.",
    )
    use_id_token = models.BooleanField(
        default=False,
        db_default=False,
        help_text="Read the user information from the id token instead of the user "
        "info endpoint.",
    )
    email_attr_key = models.CharField(
        max_length=32,
        default="email",
        db_default="email",
        blank=True,
        help_text="The key of the email address in the user information.",
    )
    first_name_attr_key = models.CharField(
        max_length=32,
        default="name",
        db_default="name",
        blank=True,
        help_text="The key of the first name in the user information.",
    )
    last_name_attr_key = models.CharField(
        max_length=32,
        default="",
        db_default="",
        blank=True,
        help_text="The key of the last name in the user information.",
    )

    class Meta:
        abstract = True


class SamlMixin(models.Model):
    """
    The fields describing a SAML identity provider. It's shared by the instance wide
    provider and the one of an application.
    """

    metadata = models.TextField(
        blank=True,
        default="",
        db_default="",
        help_text="The XML metadata of the identity provider.",
    )
    is_verified = models.BooleanField(
        default=False,
        db_default=False,
        help_text="Whether a user has logged in with this provider since its "
        "metadata was last changed.",
    )
    email_attr_key = models.CharField(
        max_length=32,
        default="user.email",
        db_default="user.email",
        blank=True,
        help_text="The SAML attribute that holds the email address.",
    )
    first_name_attr_key = models.CharField(
        max_length=32,
        default="user.first_name",
        db_default="user.first_name",
        blank=True,
        help_text="The SAML attribute that holds the first name.",
    )
    last_name_attr_key = models.CharField(
        max_length=32,
        default="user.last_name",
        db_default="user.last_name",
        blank=True,
        help_text="The SAML attribute that holds the last name.",
    )

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        # A provider that has been verified with other metadata isn't verified
        # anymore.
        if self.pk and self.is_verified:
            previous_metadata = (
                type(self)
                .objects.filter(pk=self.pk)
                .values_list("metadata", flat=True)
                .first()
            )
            if previous_metadata is not None and previous_metadata != self.metadata:
                self.is_verified = False
        super().save(*args, **kwargs)


class GoogleAuthProviderModel(OAuth2ClientMixin, AuthProviderModel):
    pass


class FacebookAuthProviderModel(OAuth2ClientMixin, AuthProviderModel):
    pass


class GitHubAuthProviderModel(OAuth2ClientMixin, AuthProviderModel):
    pass


class GitLabAuthProviderModel(OAuth2ClientMixin, AuthProviderModel):
    base_url = models.URLField(
        help_text="Base URL of the GitLab instance.", default="https://gitlab.com"
    )


class OpenIdConnectAuthProviderModel(OIDCMixin, AuthProviderModel):
    pass


class SamlAuthProviderModel(SamlMixin, AuthProviderModel):
    class Meta:
        ordering = ["domain"]


class LocalBaserowUserSource(UserSource):
    """
    A user source that reads its users from the rows of a Baserow table.
    """

    table = models.ForeignKey(
        Table,
        help_text="The table the users are read from.",
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    email_field = models.ForeignKey(
        Field,
        help_text="The field of the table that holds the email address.",
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    name_field = models.ForeignKey(
        Field,
        help_text="The field of the table that holds the name.",
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    role_field = models.ForeignKey(
        Field,
        help_text="The field of the table that holds the role.",
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )


class LocalBaserowPasswordAppAuthProvider(AppAuthProvider):
    password_field = models.ForeignKey(
        Field,
        help_text="The field of the user table that holds the password.",
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    @property
    def is_configured(self) -> bool:
        return self.get_type().is_configured(self)


class SamlAppAuthProviderModel(SamlMixin, AppAuthProvider):
    pass


class OpenIdConnectAppAuthProviderModel(OIDCMixin, AppAuthProvider):
    pass
