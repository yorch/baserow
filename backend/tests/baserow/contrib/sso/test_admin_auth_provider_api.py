from unittest.mock import patch

from django.shortcuts import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
)

from baserow.contrib.sso.exceptions import InvalidProviderUrl
from baserow.contrib.sso.models import (
    GitLabAuthProviderModel,
    GoogleAuthProviderModel,
    OpenIdConnectAuthProviderModel,
    SamlAuthProviderModel,
)
from baserow.core.auth_provider.handler import PasswordProviderHandler

from .saml_helpers import get_identity_provider, get_second_identity_provider

OIDC_DISCOVERY = {
    "authorization_url": "https://oidc.example.com/authorize",
    "access_token_url": "https://oidc.example.com/token",
    "user_info_url": "https://oidc.example.com/userinfo",
    "jwks_url": "https://oidc.example.com/jwks",
    "issuer": "https://oidc.example.com",
}


def admin_headers(data_fixture):
    admin = data_fixture.create_user(is_staff=True)
    return admin, {"HTTP_AUTHORIZATION": f"JWT {data_fixture.generate_token(admin)}"}


def saml_body(**kwargs):
    return {
        "type": "saml",
        "domain": "example.com",
        "metadata": get_identity_provider().metadata,
        **kwargs,
    }


@pytest.mark.django_db
def test_admin_auth_provider_endpoints_require_staff(api_client, data_fixture):
    user = data_fixture.create_user()
    headers = {"HTTP_AUTHORIZATION": f"JWT {data_fixture.generate_token(user)}"}
    url = reverse("api:admin_auth_provider:list")

    assert api_client.get(url).status_code == HTTP_401_UNAUTHORIZED
    assert api_client.get(url, **headers).status_code == HTTP_403_FORBIDDEN
    assert (
        api_client.post(url, {"type": "google"}, format="json", **headers).status_code
        == HTTP_403_FORBIDDEN
    )


@pytest.mark.django_db
def test_list_auth_provider_types(api_client, data_fixture):
    _, headers = admin_headers(data_fixture)
    PasswordProviderHandler.get()

    response = api_client.get(reverse("api:admin_auth_provider:list"), **headers)

    assert response.status_code == HTTP_200_OK
    types = {t["type"]: t for t in response.json()["auth_provider_types"]}
    assert set(types) == {
        "password",
        "saml",
        "google",
        "facebook",
        "github",
        "gitlab",
        "openid_connect",
    }
    assert types["password"]["can_create_new"] is False
    assert types["password"]["can_delete_existing"] is False
    assert types["saml"]["can_create_new"] is True
    assert types["saml"]["acs_url"].endswith("/api/sso/saml/acs/")
    assert types["saml"]["relay_state_url"].endswith("/all-workspaces")
    assert len(types["password"]["auth_providers"]) == 1


@pytest.mark.django_db
def test_create_oauth2_providers(api_client, data_fixture):
    _, headers = admin_headers(data_fixture)
    url = reverse("api:admin_auth_provider:list")

    response = api_client.post(
        url,
        {"type": "google", "name": "Google", "client_id": "id", "secret": "s"},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["type"] == "google"
    assert body["name"] == "Google"
    assert body["client_id"] == "id"
    assert body["enabled"] is True
    assert GoogleAuthProviderModel.objects.count() == 1

    response = api_client.post(
        url,
        {
            "type": "gitlab",
            "name": "GitLab",
            "base_url": "https://gitlab.example.com",
            "client_id": "id",
            "secret": "s",
        },
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["base_url"] == "https://gitlab.example.com"
    assert GitLabAuthProviderModel.objects.count() == 1


@pytest.mark.django_db
def test_create_provider_validation(api_client, data_fixture):
    _, headers = admin_headers(data_fixture)
    url = reverse("api:admin_auth_provider:list")

    response = api_client.post(url, {"type": "google"}, format="json", **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"

    response = api_client.post(url, {"type": "nope"}, format="json", **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"

    response = api_client.post(url, {"name": "x"}, format="json", **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_password_provider_cannot_be_created_or_deleted(api_client, data_fixture):
    _, headers = admin_headers(data_fixture)
    password_provider = PasswordProviderHandler.get()

    response = api_client.post(
        reverse("api:admin_auth_provider:list"),
        {"type": "password"},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_AUTH_PROVIDER_CANNOT_BE_CREATED"

    # A second provider is needed to have a provider left over.
    GoogleAuthProviderModel.objects.create(name="g", client_id="c", secret="s")
    response = api_client.delete(
        reverse(
            "api:admin_auth_provider:item",
            kwargs={"auth_provider_id": password_provider.id},
        ),
        **headers,
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_AUTH_PROVIDER_CANNOT_BE_DELETED"


@pytest.mark.django_db
def test_get_update_delete_provider(api_client, data_fixture):
    _, headers = admin_headers(data_fixture)
    PasswordProviderHandler.get()
    provider = GoogleAuthProviderModel.objects.create(
        name="g", client_id="c", secret="s"
    )
    url = reverse(
        "api:admin_auth_provider:item", kwargs={"auth_provider_id": provider.id}
    )

    response = api_client.get(url, **headers)
    assert response.status_code == HTTP_200_OK
    assert response.json()["name"] == "g"

    response = api_client.patch(
        url, {"name": "new", "enabled": False}, format="json", **headers
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["name"] == "new"
    assert response.json()["enabled"] is False

    response = api_client.delete(url, **headers)
    assert response.status_code == HTTP_204_NO_CONTENT
    assert not GoogleAuthProviderModel.objects.exists()

    response = api_client.get(url, **headers)
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_AUTH_PROVIDER_DOES_NOT_EXIST"


@pytest.mark.django_db
def test_last_enabled_provider_is_protected(api_client, data_fixture):
    _, headers = admin_headers(data_fixture)
    password_provider = PasswordProviderHandler.get()
    provider = GoogleAuthProviderModel.objects.create(
        name="g", client_id="c", secret="s"
    )
    password_url = reverse(
        "api:admin_auth_provider:item",
        kwargs={"auth_provider_id": password_provider.id},
    )
    google_url = reverse(
        "api:admin_auth_provider:item", kwargs={"auth_provider_id": provider.id}
    )

    # Disabling the password provider is fine while google stays enabled.
    response = api_client.patch(
        password_url, {"enabled": False}, format="json", **headers
    )
    assert response.status_code == HTTP_200_OK

    response = api_client.patch(
        google_url, {"enabled": False}, format="json", **headers
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_CANNOT_DISABLE_ALL_AUTH_PROVIDERS"

    response = api_client.delete(google_url, **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_CANNOT_DISABLE_ALL_AUTH_PROVIDERS"
    assert GoogleAuthProviderModel.objects.count() == 1


@pytest.mark.django_db
def test_next_provider_id(api_client, data_fixture):
    _, headers = admin_headers(data_fixture)
    response = api_client.get(reverse("api:admin_auth_provider:next_id"), **headers)
    assert response.status_code == HTTP_200_OK
    first = response.json()["next_provider_id"]
    assert isinstance(first, int)

    provider = GoogleAuthProviderModel.objects.create(
        name="g", client_id="c", secret="s"
    )
    assert provider.id >= first


@pytest.mark.django_db
def test_create_saml_provider(api_client, data_fixture):
    _, headers = admin_headers(data_fixture)
    url = reverse("api:admin_auth_provider:list")

    response = api_client.post(url, saml_body(), format="json", **headers)

    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["domain"] == "example.com"
    assert body["is_verified"] is False
    assert body["email_attr_key"] == "user.email"
    assert body["first_name_attr_key"] == "user.first_name"
    provider = SamlAuthProviderModel.objects.get()
    assert provider.metadata == get_identity_provider().metadata


@pytest.mark.django_db
def test_saml_provider_validation(api_client, data_fixture):
    _, headers = admin_headers(data_fixture)
    url = reverse("api:admin_auth_provider:list")

    # Metadata and domain are required.
    response = api_client.post(url, {"type": "saml"}, format="json", **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert set(response.json()["detail"]) == {"domain", "metadata"}

    response = api_client.post(
        url, saml_body(metadata="<not-metadata/>"), format="json", **headers
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["detail"]["metadata"][0]["code"] == "invalid_metadata"

    response = api_client.post(
        url, saml_body(domain="not a domain"), format="json", **headers
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert "domain" in response.json()["detail"]


@pytest.mark.django_db
def test_saml_domain_must_be_unique(api_client, data_fixture):
    _, headers = admin_headers(data_fixture)
    url = reverse("api:admin_auth_provider:list")
    assert (
        api_client.post(url, saml_body(), format="json", **headers).status_code
        == HTTP_200_OK
    )

    response = api_client.post(url, saml_body(), format="json", **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_SAML_PROVIDER_FOR_DOMAIN_ALREADY_EXISTS"

    other = api_client.post(
        url, saml_body(domain="other.com"), format="json", **headers
    ).json()
    response = api_client.patch(
        reverse(
            "api:admin_auth_provider:item", kwargs={"auth_provider_id": other["id"]}
        ),
        {"domain": "example.com"},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_SAML_PROVIDER_FOR_DOMAIN_ALREADY_EXISTS"

    # Keeping its own domain is fine.
    response = api_client.patch(
        reverse(
            "api:admin_auth_provider:item", kwargs={"auth_provider_id": other["id"]}
        ),
        {"domain": "other.com"},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK


@pytest.mark.django_db
def test_changing_saml_metadata_resets_verification(api_client, data_fixture):
    _, headers = admin_headers(data_fixture)
    provider = SamlAuthProviderModel.objects.create(
        domain="example.com",
        metadata=get_identity_provider().metadata,
        is_verified=True,
    )
    url = reverse(
        "api:admin_auth_provider:item", kwargs={"auth_provider_id": provider.id}
    )

    # The same metadata keeps the verification.
    response = api_client.patch(
        url, {"metadata": get_identity_provider().metadata}, format="json", **headers
    )
    assert response.json()["is_verified"] is True

    response = api_client.patch(
        url,
        {"metadata": get_second_identity_provider().metadata},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["is_verified"] is False


@pytest.mark.django_db
def test_is_verified_cannot_be_set_through_the_api(api_client, data_fixture):
    _, headers = admin_headers(data_fixture)
    response = api_client.post(
        reverse("api:admin_auth_provider:list"),
        saml_body(is_verified=True),
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["is_verified"] is False


@pytest.mark.django_db
@patch("baserow.contrib.sso.auth_provider_types.discover_openid_configuration")
def test_create_openid_connect_provider_discovers_endpoints(
    mock_discover, api_client, data_fixture
):
    mock_discover.return_value = OIDC_DISCOVERY
    _, headers = admin_headers(data_fixture)

    response = api_client.post(
        reverse("api:admin_auth_provider:list"),
        {
            "type": "openid_connect",
            "name": "OIDC",
            "base_url": "https://oidc.example.com",
            "client_id": "id",
            "secret": "s",
        },
        format="json",
        **headers,
    )

    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["use_id_token"] is False
    assert "authorization_url" not in body
    provider = OpenIdConnectAuthProviderModel.objects.get()
    assert provider.authorization_url == "https://oidc.example.com/authorize"
    assert provider.access_token_url == "https://oidc.example.com/token"
    assert provider.jwks_url == "https://oidc.example.com/jwks"
    assert provider.issuer == "https://oidc.example.com"
    mock_discover.assert_called_once_with("https://oidc.example.com")


@pytest.mark.django_db
@patch("baserow.contrib.sso.auth_provider_types.discover_openid_configuration")
def test_openid_connect_provider_invalid_url(mock_discover, api_client, data_fixture):
    mock_discover.side_effect = InvalidProviderUrl()
    _, headers = admin_headers(data_fixture)

    response = api_client.post(
        reverse("api:admin_auth_provider:list"),
        {
            "type": "openid_connect",
            "name": "OIDC",
            "base_url": "https://oidc.example.com",
            "client_id": "id",
            "secret": "s",
        },
        format="json",
        **headers,
    )

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_INVALID_PROVIDER_URL"
    assert not OpenIdConnectAuthProviderModel.objects.exists()


@pytest.mark.django_db
@patch("baserow.contrib.sso.auth_provider_types.discover_openid_configuration")
def test_update_openid_connect_provider_rediscovers(
    mock_discover, api_client, data_fixture
):
    mock_discover.return_value = {**OIDC_DISCOVERY, "issuer": "https://new.example.com"}
    _, headers = admin_headers(data_fixture)
    provider = OpenIdConnectAuthProviderModel.objects.create(
        name="OIDC",
        base_url="https://oidc.example.com",
        client_id="id",
        secret="s",
        authorization_url="https://oidc.example.com/authorize",
        access_token_url="https://oidc.example.com/token",
        user_info_url="https://oidc.example.com/userinfo",
    )

    response = api_client.patch(
        reverse(
            "api:admin_auth_provider:item", kwargs={"auth_provider_id": provider.id}
        ),
        {"base_url": "https://new.example.com"},
        format="json",
        **headers,
    )

    assert response.status_code == HTTP_200_OK
    provider.refresh_from_db()
    assert provider.base_url == "https://new.example.com"
    assert provider.issuer == "https://new.example.com"
