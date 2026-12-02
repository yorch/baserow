import shutil
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.shortcuts import reverse

import pytest
from rest_framework.status import HTTP_302_FOUND

from baserow.contrib.sso.models import SamlAppAuthProviderModel

from .helpers import setup_user_source
from .saml_helpers import get_identity_provider, get_second_identity_provider

pytestmark = pytest.mark.skipif(
    shutil.which("xmlsec1") is None, reason="xmlsec1 is needed to check signatures"
)

ACS_URL = f"{settings.PUBLIC_BACKEND_URL}/api/user-source/sso/saml/acs/"


def preview_url(builder, path="page"):
    return f"{settings.BUILDER_PREVIEW_URL}/builder/preview/{builder.id}/{path}"


def query_of(response):
    return {k: v[0] for k, v in parse_qs(urlparse(response["Location"]).query).items()}


def create_provider(data, domain=None, idp=None, **kwargs):
    idp = idp or get_identity_provider()
    return SamlAppAuthProviderModel.objects.create(
        user_source=data["user_source"],
        domain=domain,
        metadata=idp.metadata,
        **kwargs,
    )


def saml_response(email="new.user@example.com", idp=None):
    idp = idp or get_identity_provider()
    return idp.create_response(
        ACS_URL,
        {
            "user.email": email,
            "user.first_name": "Jane",
            "user.last_name": "Doe",
        },
        email,
    )


def post_acs(api_client, response, relay_state):
    return api_client.post(
        reverse("api:user_sources:sso_saml:acs"),
        {"SAMLResponse": response, "RelayState": relay_state},
        format="multipart",
    )


@pytest.mark.django_db
def test_login_redirects_to_the_identity_provider(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data)

    response = api_client.get(
        reverse(
            "api:user_sources:sso_saml:login",
            kwargs={"user_source_uid": data["user_source"].uid},
        ),
        {"original": preview_url(data["builder"])},
    )

    assert response.status_code == HTTP_302_FOUND
    assert response["Location"].startswith(get_identity_provider().sso_url)
    assert "RelayState=" in response["Location"]


@pytest.mark.django_db
def test_login_without_provider_redirects_back_with_an_error(api_client, data_fixture):
    data = setup_user_source(data_fixture)

    response = api_client.get(
        reverse(
            "api:user_sources:sso_saml:login",
            kwargs={"user_source_uid": data["user_source"].uid},
        ),
        {"original": preview_url(data["builder"])},
    )

    assert response.status_code == HTTP_302_FOUND
    assert response["Location"].startswith(preview_url(data["builder"], ""))
    assert f"saml_error__{data['user_source'].id}" in query_of(response)


@pytest.mark.django_db
def test_login_of_an_unknown_user_source(api_client, data_fixture):
    response = api_client.get(
        reverse(
            "api:user_sources:sso_saml:login", kwargs={"user_source_uid": "unknown"}
        )
    )

    assert response.status_code == 404


@pytest.mark.django_db
def test_login_picks_the_provider_of_the_email_domain(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data, domain="first.com")
    second = get_second_identity_provider()
    create_provider(data, domain="second.com", idp=second)

    response = api_client.get(
        reverse(
            "api:user_sources:sso_saml:login",
            kwargs={"user_source_uid": data["user_source"].uid},
        ),
        {"original": preview_url(data["builder"]), "email": "a@second.com"},
    )

    assert response.status_code == HTTP_302_FOUND
    assert response["Location"].startswith(second.sso_url)


@pytest.mark.django_db
def test_acs_creates_the_application_user_and_redirects_with_a_token(
    api_client, data_fixture
):
    data = setup_user_source(data_fixture)
    provider = create_provider(data)
    relay_state = preview_url(data["builder"])

    response = post_acs(api_client, saml_response(), relay_state)

    assert response.status_code == HTTP_302_FOUND
    assert response["Location"].startswith(relay_state)
    query = query_of(response)
    assert query[f"user_source_saml_token__{data['user_source'].id}"]

    # The user was created in the table of the user source.
    user_source = data["user_source"]
    created = user_source.get_type().get_user(user_source, email="new.user@example.com")
    assert created.username == "Jane Doe"
    provider.refresh_from_db()
    assert provider.is_verified is True


@pytest.mark.django_db
def test_acs_logs_in_an_existing_application_user(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data)

    response = post_acs(
        api_client,
        saml_response("admin@example.com"),
        preview_url(data["builder"]),
    )

    assert f"user_source_saml_token__{data['user_source'].id}" in query_of(response)
    assert data["table"].get_model().objects.count() == 3


@pytest.mark.django_db
def test_acs_rejects_a_response_for_another_identity_provider(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data)

    response = post_acs(
        api_client,
        saml_response(idp=get_second_identity_provider()),
        preview_url(data["builder"]),
    )

    assert response.status_code == 400 or response.status_code == HTTP_302_FOUND
    assert f"user_source_saml_token__{data['user_source'].id}" not in (
        query_of(response) if response.status_code == HTTP_302_FOUND else {}
    )
    assert data["table"].get_model().objects.count() == 3


@pytest.mark.django_db
def test_acs_requires_a_relay_state_of_an_application(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data)

    for relay_state in (
        "",
        "https://evil.example.org/",
        f"{settings.PUBLIC_WEB_FRONTEND_URL}/x",
    ):
        response = post_acs(api_client, saml_response(), relay_state)
        assert response.status_code == 400 or "token" not in response.get(
            "Location", ""
        )

    assert data["table"].get_model().objects.count() == 3


@pytest.mark.django_db
def test_acs_does_not_use_the_provider_of_another_application(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    other = setup_user_source(data_fixture)
    create_provider(other)

    response = post_acs(api_client, saml_response(), preview_url(data["builder"]))

    assert f"user_source_saml_token__{data['user_source'].id}" not in (
        query_of(response) if response.status_code == HTTP_302_FOUND else {}
    )
    assert data["table"].get_model().objects.count() == 3
    assert other["table"].get_model().objects.count() == 3


@pytest.mark.django_db
def test_disabled_provider_is_not_used(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    create_provider(data, enabled=False)

    response = api_client.get(
        reverse(
            "api:user_sources:sso_saml:login",
            kwargs={"user_source_uid": data["user_source"].uid},
        ),
        {"original": preview_url(data["builder"])},
    )

    assert f"saml_error__{data['user_source'].id}" in query_of(response)


@pytest.mark.django_db
def test_callback_params_cannot_be_forged_through_original(api_client, data_fixture):
    data = setup_user_source(data_fixture)

    forged = (
        preview_url(data["builder"])
        + f"?user_source_saml_token__{data['user_source'].id}=forged"
    )
    response = api_client.get(
        reverse(
            "api:user_sources:sso_saml:login",
            kwargs={"user_source_uid": data["user_source"].uid},
        ),
        {"original": forged},
    )

    query = query_of(response)
    assert query[f"saml_error__{data['user_source'].id}"]
    assert f"user_source_saml_token__{data['user_source'].id}" not in query
