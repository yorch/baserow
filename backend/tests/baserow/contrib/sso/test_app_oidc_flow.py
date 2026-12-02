from urllib.parse import parse_qs, urlparse

from django.shortcuts import reverse

import pytest
import responses
from rest_framework.status import HTTP_302_FOUND

from baserow.contrib.sso.models import OpenIdConnectAppAuthProviderModel

from .helpers import setup_user_source
from .test_app_saml_flow import preview_url

BASE_URL = "https://oidc.example.com"
TOKEN_URL = f"{BASE_URL}/token"
USERINFO_URL = f"{BASE_URL}/userinfo"


def create_provider(data, **kwargs):
    values = {
        "user_source": data["user_source"],
        "name": "OIDC",
        "base_url": BASE_URL,
        "client_id": "client-id",
        "secret": "client-secret",
        "authorization_url": f"{BASE_URL}/authorize",
        "access_token_url": TOKEN_URL,
        "user_info_url": USERINFO_URL,
        "jwks_url": "",
        "issuer": "",
        "use_id_token": False,
        "email_attr_key": "email",
        "first_name_attr_key": "name",
        "last_name_attr_key": "",
    }
    values.update(kwargs)
    return OpenIdConnectAppAuthProviderModel.objects.create(**values)


def login(api_client, data, **params):
    return api_client.get(
        reverse(
            "api:user_sources:sso_oauth2_openid_connect:login",
            kwargs={"user_source_uid": data["user_source"].uid},
        ),
        params,
    )


def callback(api_client, data, **params):
    return api_client.get(
        reverse(
            "api:user_sources:sso_oauth2_openid_connect:callback",
            kwargs={"user_source_uid": data["user_source"].uid},
        ),
        params,
    )


def query(response):
    return {k: v[0] for k, v in parse_qs(urlparse(response["Location"]).query).items()}


@pytest.mark.django_db
def test_login_redirects_to_the_authorization_url(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data)

    response = login(
        api_client, data, iss=BASE_URL, original=preview_url(data["builder"])
    )

    assert response.status_code == HTTP_302_FOUND
    assert response["Location"].startswith(f"{BASE_URL}/authorize")
    params = query(response)
    assert params["client_id"] == "client-id"
    assert params["state"]
    assert (
        f"/api/user-source/{data['user_source'].uid}/sso/oauth2/"
        in (params["redirect_uri"])
    )


@pytest.mark.django_db
def test_login_matches_the_issuer_after_standardization(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data)

    response = login(
        api_client,
        data,
        iss=BASE_URL.upper() + "/",
        original=preview_url(data["builder"]),
    )

    assert response["Location"].startswith(f"{BASE_URL}/authorize")


@pytest.mark.django_db
def test_login_with_an_unknown_issuer_or_disabled_provider(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data, enabled=False)
    error_param = f"oidc_error__{data['user_source'].id}"

    for iss in (BASE_URL, "https://other.example.com", None):
        params = {"original": preview_url(data["builder"])}
        if iss:
            params["iss"] = iss
        response = login(api_client, data, **params)
        assert response.status_code == HTTP_302_FOUND
        assert response["Location"].startswith(preview_url(data["builder"], ""))
        assert error_param in query(response)


@pytest.mark.django_db
def test_login_of_an_unknown_user_source(api_client):
    response = api_client.get(
        reverse(
            "api:user_sources:sso_oauth2_openid_connect:login",
            kwargs={"user_source_uid": "unknown"},
        )
    )

    assert response.status_code == 404


@pytest.mark.django_db
def test_login_does_not_use_the_providers_of_another_user_source(
    api_client, data_fixture
):
    data = setup_user_source(data_fixture)
    other = setup_user_source(data_fixture)
    create_provider(other)

    response = login(
        api_client, data, iss=BASE_URL, original=preview_url(data["builder"])
    )

    assert f"oidc_error__{data['user_source'].id}" in query(response)


@pytest.mark.django_db
@responses.activate
def test_callback_creates_the_user_and_redirects_with_a_token(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data)
    responses.add(
        responses.POST,
        TOKEN_URL,
        json={"access_token": "access", "token_type": "Bearer"},
    )
    responses.add(
        responses.GET,
        USERINFO_URL,
        json={
            "email": "oidc.user@example.com",
            "name": "Oidc User",
            "email_verified": True,
        },
    )
    original = preview_url(data["builder"], "page")
    state = query(login(api_client, data, iss=BASE_URL, original=original))["state"]

    response = callback(api_client, data, code="the-code", state=state)

    assert response.status_code == HTTP_302_FOUND
    assert response["Location"].startswith(original)
    assert query(response)[f"user_source_oidc_token__{data['user_source'].id}"]
    user_source = data["user_source"]
    created = user_source.get_type().get_user(
        user_source, email="oidc.user@example.com"
    )
    assert created.username == "Oidc User"


@pytest.mark.django_db
@responses.activate
def test_callback_logs_in_an_existing_user(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data)
    responses.add(
        responses.POST,
        TOKEN_URL,
        json={"access_token": "access", "token_type": "Bearer"},
    )
    responses.add(
        responses.GET,
        USERINFO_URL,
        json={
            "email": "ADMIN@example.com",
            "name": "Whatever",
            "email_verified": True,
        },
    )
    original = preview_url(data["builder"])
    state = query(login(api_client, data, iss=BASE_URL, original=original))["state"]

    response = callback(api_client, data, code="the-code", state=state)

    assert f"user_source_oidc_token__{data['user_source'].id}" in query(response)
    assert data["table"].get_model().objects.count() == 3


@pytest.mark.django_db
def test_callback_without_a_login_is_refused(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data)

    response = callback(api_client, data, code="the-code", state="forged")

    assert response.status_code == HTTP_302_FOUND
    assert f"user_source_oidc_token__{data['user_source'].id}" not in query(response)
    assert data["table"].get_model().objects.count() == 3


@pytest.mark.django_db
def test_callback_with_a_wrong_state_or_without_a_code(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data)
    original = preview_url(data["builder"])
    state = query(login(api_client, data, iss=BASE_URL, original=original))["state"]

    response = callback(api_client, data, code="the-code", state="wrong")
    assert f"oidc_error__{data['user_source'].id}" in query(response)

    response = callback(api_client, data, state=state)
    assert f"oidc_error__{data['user_source'].id}" in query(response)
    assert f"user_source_oidc_token__{data['user_source'].id}" not in query(response)


@pytest.mark.django_db
@responses.activate
def test_callback_with_a_failing_provider(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data)
    responses.add(responses.POST, TOKEN_URL, status=500)
    original = preview_url(data["builder"])
    state = query(login(api_client, data, iss=BASE_URL, original=original))["state"]

    response = callback(api_client, data, code="the-code", state=state)

    assert f"oidc_error__{data['user_source'].id}" in query(response)
    assert data["table"].get_model().objects.count() == 3
