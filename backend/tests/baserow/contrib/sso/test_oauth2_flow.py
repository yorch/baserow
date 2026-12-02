import json
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.shortcuts import reverse
from django.test.utils import override_settings

import pytest
import responses
from rest_framework.status import HTTP_302_FOUND

from baserow.contrib.sso.exceptions import AuthFlowError
from baserow.contrib.sso.models import (
    FacebookAuthProviderModel,
    GitHubAuthProviderModel,
    GitLabAuthProviderModel,
    GoogleAuthProviderModel,
    OpenIdConnectAuthProviderModel,
)
from baserow.contrib.sso.oauth2 import (
    consume_oauth_state,
    get_provider_marker,
    store_oauth_state,
)
from baserow.core.auth_provider.exceptions import UnverifiedEmailFromProvider
from baserow.core.registries import auth_provider_type_registry

User = get_user_model()
FRONTEND = settings.PUBLIC_WEB_FRONTEND_URL

GOOGLE_TOKEN = "https://www.googleapis.com/oauth2/v4/token"
GOOGLE_USERINFO = "https://www.googleapis.com/oauth2/v1/userinfo"
TOKEN_RESPONSE = {"access_token": "access", "token_type": "Bearer"}


def google_provider(**kwargs):
    return GoogleAuthProviderModel.objects.create(
        name="Google", client_id="client-id", secret="client-secret", **kwargs
    )


def oidc_provider(**kwargs):
    values = {
        "name": "OIDC",
        "base_url": "https://oidc.example.com",
        "client_id": "client-id",
        "secret": "client-secret",
        "authorization_url": "https://oidc.example.com/authorize",
        "access_token_url": "https://oidc.example.com/token",
        "user_info_url": "https://oidc.example.com/userinfo",
        "jwks_url": "https://oidc.example.com/jwks",
        "issuer": "https://oidc.example.com",
    }
    values.update(kwargs)
    return OpenIdConnectAuthProviderModel.objects.create(**values)


def login(api_client, provider, **params):
    response = api_client.get(
        reverse("api:sso:oauth2:login", kwargs={"provider_id": provider.id}), params
    )
    assert response.status_code == HTTP_302_FOUND
    return response


def state_of(response):
    return parse_qs(urlparse(response["Location"]).query)["state"][0]


def callback(api_client, provider, state, code="the-code"):
    params = {"code": code}
    if state is not None:
        params["state"] = state
    return api_client.get(
        reverse("api:sso:oauth2:callback", kwargs={"provider_id": provider.id}), params
    )


def error_of(response):
    assert response.status_code == HTTP_302_FOUND
    assert response["Location"].startswith(f"{FRONTEND}/login/error")
    return parse_qs(urlparse(response["Location"]).query)["error"][0]


def mock_google(email="user@example.com", **extra):
    responses.add(responses.POST, GOOGLE_TOKEN, json=TOKEN_RESPONSE)
    responses.add(
        responses.GET,
        GOOGLE_USERINFO,
        json={"email": email, "name": "Jane Doe", **extra},
    )


@pytest.mark.django_db
def test_login_redirects_to_the_authorization_url(api_client):
    provider = google_provider()

    response = login(api_client, provider)

    location = urlparse(response["Location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == (
        "https://accounts.google.com/o/oauth2/v2/auth"
    )
    query = parse_qs(location.query)
    assert query["client_id"] == ["client-id"]
    assert query["response_type"] == ["code"]
    assert query["redirect_uri"] == [
        f"{settings.OAUTH_BACKEND_URL}/api/sso/oauth2/callback/{provider.id}/"
    ]
    assert "userinfo.email" in query["scope"][0]
    assert query["state"][0]


@pytest.mark.django_db
def test_login_with_unknown_or_disabled_provider(api_client):
    response = api_client.get(
        reverse("api:sso:oauth2:login", kwargs={"provider_id": 9999})
    )
    assert error_of(response) == "errorProviderDoesNotExist"

    provider = google_provider(enabled=False)
    response = api_client.get(
        reverse("api:sso:oauth2:login", kwargs={"provider_id": provider.id})
    )
    assert error_of(response) == "errorProviderDoesNotExist"


@pytest.mark.django_db
def test_login_with_a_provider_that_is_not_oauth2(api_client):
    from baserow.core.auth_provider.handler import PasswordProviderHandler

    provider = PasswordProviderHandler.get()
    response = api_client.get(
        reverse("api:sso:oauth2:login", kwargs={"provider_id": provider.id})
    )
    assert error_of(response) == "errorProviderDoesNotExist"


@pytest.mark.django_db
@responses.activate
def test_callback_creates_the_user_and_logs_in(api_client):
    provider = google_provider()
    mock_google()

    state = state_of(
        login(api_client, provider, original="/workspace/3", language="nl")
    )
    response = callback(api_client, provider, state)

    assert response.status_code == HTTP_302_FOUND
    location = urlparse(response["Location"])
    assert location.path == "/workspace/3"
    query = parse_qs(location.query)
    assert query["token"] and query["user_session"]
    user = User.objects.get(email="user@example.com")
    assert user.first_name == "Jane Doe"
    assert user.profile.language == "nl"
    assert provider.users.filter(id=user.id).exists()


@pytest.mark.django_db
@responses.activate
def test_callback_existing_user_of_another_provider(api_client, data_fixture):
    provider = google_provider()
    data_fixture.create_user(email="user@example.com")
    mock_google()

    state = state_of(login(api_client, provider))
    response = callback(api_client, provider, state)

    assert error_of(response) == "errorDifferentProvider"


@pytest.mark.django_db
@responses.activate
def test_callback_existing_user_of_the_same_provider(api_client, data_fixture):
    provider = google_provider()
    user = data_fixture.create_user(email="user@example.com")
    provider.users.add(user)
    mock_google()

    state = state_of(login(api_client, provider))
    response = callback(api_client, provider, state)

    assert response.status_code == HTTP_302_FOUND
    assert "token" in parse_qs(urlparse(response["Location"]).query)


@pytest.mark.django_db
@responses.activate
def test_callback_deactivated_user(api_client, data_fixture):
    provider = google_provider()
    user = data_fixture.create_user(email="user@example.com", is_active=False)
    provider.users.add(user)
    mock_google()

    state = state_of(login(api_client, provider))

    assert error_of(callback(api_client, provider, state)) == "errorUserDeactivated"


@pytest.mark.django_db
@responses.activate
def test_original_url_must_be_relative(api_client):
    provider = google_provider()
    mock_google()

    state = state_of(login(api_client, provider, original="https://evil.example.org/"))
    response = callback(api_client, provider, state)

    assert response["Location"].startswith(f"{FRONTEND}/all-workspaces?")


@pytest.mark.django_db
def test_callback_state_checks(api_client):
    provider = google_provider()
    other = google_provider()

    # Nothing was started.
    assert error_of(callback(api_client, provider, "state")) == "errorAuthFlowError"

    state = state_of(login(api_client, provider))
    # Missing and wrong states are refused.
    assert error_of(callback(api_client, provider, None)) == "errorAuthFlowError"
    assert error_of(callback(api_client, provider, state + "x")) == "errorAuthFlowError"
    # The state was issued for another provider.
    assert error_of(callback(api_client, other, state)) == "errorAuthFlowError"


@pytest.mark.django_db
@responses.activate
def test_failed_state_check_keeps_the_state_and_success_consumes_it(api_client):
    provider = google_provider()
    mock_google()
    state = state_of(login(api_client, provider))

    assert error_of(callback(api_client, provider, "wrong")) == "errorAuthFlowError"
    # The state is still valid.
    assert callback(api_client, provider, state).status_code == HTTP_302_FOUND
    # But can't be replayed.
    assert error_of(callback(api_client, provider, state)) == "errorAuthFlowError"


@pytest.mark.django_db
@responses.activate
def test_callback_without_a_code_or_with_a_failing_provider(api_client):
    provider = google_provider()
    state = state_of(login(api_client, provider))
    response = api_client.get(
        reverse("api:sso:oauth2:callback", kwargs={"provider_id": provider.id}),
        {"state": state, "error": "access_denied"},
    )
    assert error_of(response) == "errorAuthFlowError"

    responses.add(responses.POST, GOOGLE_TOKEN, status=500)
    state = state_of(login(api_client, provider))
    assert error_of(callback(api_client, provider, state)) == "errorAuthFlowError"


@pytest.mark.django_db
@responses.activate
def test_google_unverified_email(api_client):
    provider = google_provider()
    mock_google(verified_email=False)

    state = state_of(login(api_client, provider))

    assert error_of(callback(api_client, provider, state)) == "errorUnverifiedEmail"
    assert not User.objects.filter(email="user@example.com").exists()


@pytest.mark.django_db
@responses.activate
def test_name_falls_back_to_the_email(api_client):
    provider = google_provider()
    responses.add(responses.POST, GOOGLE_TOKEN, json=TOKEN_RESPONSE)
    responses.add(responses.GET, GOOGLE_USERINFO, json={"email": "user@example.com"})

    state = state_of(login(api_client, provider))
    callback(api_client, provider, state)

    assert User.objects.get(email="user@example.com").first_name == "user@example.com"


def test_oversized_original_is_dropped_from_the_session():
    provider = type(
        "P", (), {"id": 1, "_meta": type("M", (), {"label_lower": "a.b"})}
    )()
    session = {}
    store_oauth_state(
        session, provider, "state", {"original": "/" + "a" * 5000, "language": "en"}
    )

    assert json.loads(session["oauth_request_data"]) == {"language": "en"}


def test_consume_oauth_state_roundtrip():
    provider = type(
        "P", (), {"id": 1, "_meta": type("M", (), {"label_lower": "a.b"})}
    )()
    session = {}
    store_oauth_state(session, provider, "state", {"original": "/x"})
    assert session["oauth_state_provider"] == get_provider_marker(provider)

    with pytest.raises(AuthFlowError):
        consume_oauth_state(session, provider, "other")
    assert consume_oauth_state(session, provider, "state") == {"original": "/x"}
    assert "oauth_state" not in session


@pytest.mark.django_db
@responses.activate
def test_github_uses_the_primary_email():
    provider = GitHubAuthProviderModel.objects.create(
        name="GitHub", client_id="c", secret="s"
    )
    responses.add(
        responses.POST,
        "https://github.com/login/oauth/access_token",
        json=TOKEN_RESPONSE,
    )
    responses.add(
        responses.GET, "https://api.github.com/user", json={"name": "Octo Cat"}
    )
    responses.add(
        responses.GET,
        "https://api.github.com/user/emails",
        json=[
            {"email": "other@example.com", "primary": False, "verified": True},
            {"email": "primary@example.com", "primary": True, "verified": True},
        ],
    )

    info = provider.get_type().get_user_info(provider, "code")

    assert info.email == "primary@example.com"
    assert info.name == "Octo Cat"
    assert info.email_verified is True
    emails_call = responses.calls[-1].request
    assert emails_call.headers["Authorization"] == "token access"


@pytest.mark.django_db
@responses.activate
def test_github_unverified_and_failing_emails():
    provider = GitHubAuthProviderModel.objects.create(
        name="GitHub", client_id="c", secret="s"
    )
    responses.add(
        responses.POST,
        "https://github.com/login/oauth/access_token",
        json=TOKEN_RESPONSE,
    )
    responses.add(responses.GET, "https://api.github.com/user", json={"name": None})
    responses.add(
        responses.GET,
        "https://api.github.com/user/emails",
        json=[{"email": "first@example.com", "primary": False, "verified": False}],
    )

    info = provider.get_type().get_user_info(provider, "code")
    # Without a primary email the first one is used.
    assert info.email == "first@example.com"
    assert info.email_verified is False
    assert info.name == "first@example.com"

    responses.replace(responses.GET, "https://api.github.com/user/emails", status=403)
    with pytest.raises(AuthFlowError):
        provider.get_type().get_user_info(provider, "code")


@pytest.mark.django_db
@responses.activate
@pytest.mark.parametrize(
    "extra,verified",
    [
        ({}, True),
        ({"confirmed_at": "2024-01-01T00:00:00Z"}, True),
        ({"confirmed_at": None}, False),
    ],
)
def test_gitlab_email_verification(extra, verified):
    provider = GitLabAuthProviderModel.objects.create(
        name="GitLab", base_url="https://gitlab.example.com/", client_id="c", secret="s"
    )
    responses.add(
        responses.POST, "https://gitlab.example.com/oauth/token", json=TOKEN_RESPONSE
    )
    responses.add(
        responses.GET,
        "https://gitlab.example.com/api/v4/user",
        json={"email": "user@example.com", "name": "GL User", **extra},
    )

    info = provider.get_type().get_user_info(provider, "code")

    assert info.email == "user@example.com"
    assert info.email_verified is verified
    assert (
        provider.get_type().get_authorization_endpoint(provider)
        == "https://gitlab.example.com/oauth/authorize"
    )


@pytest.mark.django_db
@responses.activate
def test_facebook_user_info():
    provider = FacebookAuthProviderModel.objects.create(
        name="Facebook", client_id="c", secret="s"
    )
    responses.add(
        responses.POST,
        "https://graph.facebook.com/oauth/access_token",
        json=TOKEN_RESPONSE,
    )
    responses.add(
        responses.GET,
        "https://graph.facebook.com/me",
        json={"id": "1", "email": "fb@example.com", "name": "FB User"},
    )

    info = provider.get_type().get_user_info(provider, "code")

    assert info.email == "fb@example.com"
    assert info.name == "FB User"
    assert info.email_verified is True


@pytest.mark.django_db
def test_login_options_of_oauth2_providers(api_client):
    response = api_client.get(reverse("api:auth_provider:login_options"))
    assert "google" not in response.json()

    first = google_provider()
    response = api_client.get(reverse("api:auth_provider:login_options"))
    options = response.json()["google"]
    login_url = f"{settings.OAUTH_BACKEND_URL}/api/sso/oauth2/login/{first.id}/"
    assert options == {
        "type": "google",
        "items": [{"redirect_url": login_url, "name": "Google", "type": "google"}],
        "default_redirect_url": login_url,
    }

    second = google_provider()
    google_provider(enabled=False)
    options = api_client.get(reverse("api:auth_provider:login_options")).json()[
        "google"
    ]
    assert [
        item["redirect_url"].rstrip("/").split("/")[-1] for item in options["items"]
    ] == [
        str(first.id),
        str(second.id),
    ]
    assert options["default_redirect_url"] is None


@pytest.mark.django_db
def test_login_options_of_every_oauth2_type(api_client):
    GitHubAuthProviderModel.objects.create(name="GH", client_id="c", secret="s")
    GitLabAuthProviderModel.objects.create(name="GL", client_id="c", secret="s")
    FacebookAuthProviderModel.objects.create(name="FB", client_id="c", secret="s")
    oidc_provider()

    options = api_client.get(reverse("api:auth_provider:login_options")).json()

    assert {"github", "gitlab", "facebook", "openid_connect"} <= set(options)
    assert options["openid_connect"]["items"][0]["name"] == "OIDC"


# -- OpenID Connect -------------------------------------------------------------------


def mock_oidc(userinfo, token=None):
    responses.add(
        responses.POST,
        "https://oidc.example.com/token",
        json=token or TOKEN_RESPONSE,
    )
    responses.add(responses.GET, "https://oidc.example.com/userinfo", json=userinfo)


@pytest.mark.django_db
@responses.activate
def test_oidc_user_info_from_the_user_info_endpoint():
    provider = oidc_provider(last_name_attr_key="family_name")
    mock_oidc(
        {
            "email": "user@example.com",
            "name": "Jane",
            "family_name": "Doe",
            "email_verified": True,
        }
    )

    info = provider.get_type().get_user_info(provider, "code", {"language": "fr"})

    assert info.email == "user@example.com"
    assert info.name == "Jane Doe"
    assert info.language == "fr"
    assert info.email_verified is True


@pytest.mark.django_db
@responses.activate
@pytest.mark.parametrize(
    "claims,verified",
    [
        ({"email_verified": "true"}, True),
        ({"email_verified": "True"}, True),
        ({"email_verified": "false"}, False),
        ({"email_verified": False}, False),
        # Without the claim nothing says that the address was checked.
        ({}, False),
    ],
)
def test_oidc_email_verified_claim(claims, verified):
    provider = oidc_provider()
    mock_oidc({"email": "User@Example.com", "name": "Jane", **claims})

    info = provider.get_type().get_user_info(provider, "code")

    assert info.email_verified is verified


@pytest.mark.django_db
@responses.activate
def test_oidc_email_is_unverified_when_the_identifier_is_not_the_email_claim():
    provider = oidc_provider(email_attr_key="preferred_username")
    mock_oidc(
        {
            "preferred_username": "cognito-user@example.com",
            "email": "different@example.com",
            "email_verified": "false",
            "name": "Jane",
        }
    )

    info = provider.get_type().get_user_info(provider, "code")

    assert info.email == "cognito-user@example.com"
    assert info.email_verified is False


@pytest.mark.django_db
@responses.activate
def test_oidc_missing_email_fails():
    provider = oidc_provider()
    mock_oidc({"name": "Jane"})

    with pytest.raises(AuthFlowError):
        provider.get_type().get_user_info(provider, "code")


@pytest.mark.django_db
@responses.activate
def test_oidc_unverified_email_is_refused_when_signing_in(data_fixture):
    provider = oidc_provider()
    mock_oidc({"email": "user@example.com", "name": "Jane", "email_verified": "false"})
    provider_type = provider.get_type()

    info = provider_type.get_user_info(provider, "code")
    with pytest.raises(UnverifiedEmailFromProvider):
        provider_type.get_or_create_user_and_sign_in(provider, info)


@pytest.mark.django_db
def test_oidc_callback_url_and_registry():
    provider = oidc_provider()
    assert (
        auth_provider_type_registry.get("openid_connect").get_callback_url(provider)
        == f"{settings.OAUTH_BACKEND_URL}/api/sso/oauth2/callback/{provider.id}/"
    )


# -- ID token ------------------------------------------------------------------------


def make_keys(kid="key-1"):
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    jwk.update({"kid": kid, "alg": "RS256", "use": "sig"})
    return private_key, jwk


def sign(private_key, kid="key-1", **overrides):
    import jwt

    claims = {
        "iss": "https://oidc.example.com",
        "aud": "client-id",
        "sub": "123",
        "email": "user@example.com",
        "name": "Jane Doe",
        **overrides,
    }
    return jwt.encode(
        {k: v for k, v in claims.items() if v is not None},
        private_key,
        algorithm="RS256",
        headers={"kid": kid},
    )


@pytest.fixture
def clear_jwks_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db
@responses.activate
def test_oidc_id_token(clear_jwks_cache):
    provider = oidc_provider(use_id_token=True)
    private_key, jwk = make_keys()
    responses.add(responses.GET, provider.jwks_url, json={"keys": [jwk]})
    responses.add(
        responses.POST,
        provider.access_token_url,
        json={**TOKEN_RESPONSE, "id_token": sign(private_key)},
    )

    info = provider.get_type().get_user_info(provider, "code")

    assert info.email == "user@example.com"
    assert info.name == "Jane Doe"


@pytest.mark.django_db
@responses.activate
def test_oidc_id_token_is_required_and_verified(clear_jwks_cache):
    provider = oidc_provider(use_id_token=True)
    private_key, jwk = make_keys()
    other_key, _ = make_keys()
    responses.add(responses.GET, provider.jwks_url, json={"keys": [jwk]})

    # No id token.
    responses.add(responses.POST, provider.access_token_url, json=TOKEN_RESPONSE)
    with pytest.raises(AuthFlowError):
        provider.get_type().get_user_info(provider, "code")

    bad_tokens = {
        "signed by another key": sign(other_key),
        "wrong audience": sign(private_key, aud="someone-else"),
        "wrong issuer": sign(private_key, iss="https://evil.example.org"),
        "expired": sign(private_key, exp=1),
    }
    for name, token in bad_tokens.items():
        responses.replace(
            responses.POST,
            provider.access_token_url,
            json={**TOKEN_RESPONSE, "id_token": token},
        )
        with pytest.raises(AuthFlowError):
            provider.get_type().get_user_info(provider, "code")


@pytest.mark.django_db
@responses.activate
def test_oidc_jwks_are_cached_and_refetched_for_unknown_keys(clear_jwks_cache):
    provider = oidc_provider(use_id_token=True)
    first_key, first_jwk = make_keys("key-1")
    second_key, second_jwk = make_keys("key-2")
    jwks_mock = responses.add(
        responses.GET, provider.jwks_url, json={"keys": [first_jwk]}
    )

    def token_for(key, kid):
        responses.replace(
            responses.POST,
            provider.access_token_url,
            json={**TOKEN_RESPONSE, "id_token": sign(key, kid)},
        )

    responses.add(responses.POST, provider.access_token_url, json=TOKEN_RESPONSE)
    provider_type = provider.get_type()

    token_for(first_key, "key-1")
    provider_type.get_user_info(provider, "code")
    provider_type.get_user_info(provider, "code")
    assert jwks_mock.call_count == 1

    # The provider rotated its keys: an unknown kid triggers one refetch.
    responses.replace(responses.GET, provider.jwks_url, json={"keys": [second_jwk]})
    token_for(second_key, "key-2")
    info = provider_type.get_user_info(provider, "code")
    assert info.email == "user@example.com"


@pytest.mark.django_db
@responses.activate
def test_oidc_jwks_failure_is_an_auth_flow_error(clear_jwks_cache):
    provider = oidc_provider(use_id_token=True)
    private_key, _ = make_keys()
    responses.add(responses.GET, provider.jwks_url, status=500)
    responses.add(
        responses.POST,
        provider.access_token_url,
        json={**TOKEN_RESPONSE, "id_token": sign(private_key)},
    )

    with pytest.raises(AuthFlowError):
        provider.get_type().get_user_info(provider, "code")


# -- Discovery and SSRF protection ---------------------------------------------------


@pytest.mark.django_db
@responses.activate
def test_discover_openid_configuration():
    from baserow.contrib.sso.oauth2 import discover_openid_configuration

    responses.add(
        responses.GET,
        "https://oidc.example.com/.well-known/openid-configuration",
        json={
            "authorization_endpoint": "https://oidc.example.com/a",
            "token_endpoint": "https://oidc.example.com/t",
            "userinfo_endpoint": "https://oidc.example.com/u",
            "jwks_uri": "https://oidc.example.com/j",
            "issuer": "https://oidc.example.com",
        },
    )

    assert discover_openid_configuration("https://oidc.example.com/") == {
        "authorization_url": "https://oidc.example.com/a",
        "access_token_url": "https://oidc.example.com/t",
        "user_info_url": "https://oidc.example.com/u",
        "jwks_url": "https://oidc.example.com/j",
        "issuer": "https://oidc.example.com",
    }


@pytest.mark.django_db
@responses.activate
def test_discover_openid_configuration_failures():
    from baserow.contrib.sso.exceptions import InvalidProviderUrl
    from baserow.contrib.sso.oauth2 import discover_openid_configuration

    url = "https://oidc.example.com/.well-known/openid-configuration"
    responses.add(responses.GET, url, status=404)
    with pytest.raises(InvalidProviderUrl):
        discover_openid_configuration("https://oidc.example.com")

    responses.replace(responses.GET, url, json={"issuer": "x"})
    with pytest.raises(InvalidProviderUrl):
        discover_openid_configuration("https://oidc.example.com")

    responses.replace(responses.GET, url, body="not json")
    with pytest.raises(InvalidProviderUrl):
        discover_openid_configuration("https://oidc.example.com")


def test_private_addresses_are_refused_unless_allowed():
    import requests

    import advocate
    from baserow.contrib.sso.utils import (
        enforce_sso_ssrf_protection,
        get_sso_request_function,
    )

    with override_settings(BASEROW_SSO_ALLOW_PRIVATE_ADDRESS=True):
        assert get_sso_request_function() is requests.request
        session = enforce_sso_ssrf_protection(requests.Session())
        assert not isinstance(
            session.get_adapter("http://x"), advocate.ValidatingHTTPAdapter
        )

    with override_settings(BASEROW_SSO_ALLOW_PRIVATE_ADDRESS=False):
        assert get_sso_request_function() is advocate.request
        session = enforce_sso_ssrf_protection(requests.Session())
        assert isinstance(
            session.get_adapter("http://x"), advocate.ValidatingHTTPAdapter
        )
        with pytest.raises(advocate.UnacceptableAddressException):
            session.get("http://127.0.0.1:9/")


@pytest.mark.django_db
def test_discovery_refuses_private_addresses_when_not_allowed():
    from baserow.contrib.sso.exceptions import InvalidProviderUrl
    from baserow.contrib.sso.oauth2 import discover_openid_configuration

    with override_settings(BASEROW_SSO_ALLOW_PRIVATE_ADDRESS=False):
        with pytest.raises(InvalidProviderUrl):
            discover_openid_configuration("http://127.0.0.1:9")
