import shutil
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.shortcuts import reverse
from django.test.utils import override_settings

import pytest
from rest_framework.status import HTTP_200_OK, HTTP_302_FOUND, HTTP_400_BAD_REQUEST

from baserow.contrib.sso.models import SamlAuthProviderModel
from baserow.core.handler import CoreHandler

from .saml_helpers import get_identity_provider, get_second_identity_provider

pytestmark = pytest.mark.skipif(
    shutil.which("xmlsec1") is None, reason="xmlsec1 is needed to check signatures"
)

User = get_user_model()

ACS_URL = f"{settings.PUBLIC_BACKEND_URL}/api/sso/saml/acs/"
FRONTEND = settings.PUBLIC_WEB_FRONTEND_URL


def query_of(response):
    return {k: v[0] for k, v in parse_qs(urlparse(response["Location"]).query).items()}


def create_provider(domain="example.com", idp=None, **kwargs):
    idp = idp or get_identity_provider()
    return SamlAuthProviderModel.objects.create(
        domain=domain, metadata=idp.metadata, **kwargs
    )


def saml_response(email="user@example.com", idp=None, **attributes):
    idp = idp or get_identity_provider()
    return idp.create_response(
        ACS_URL,
        {
            "user.email": email,
            "user.first_name": "Jane",
            "user.last_name": "Doe",
            **attributes,
        },
        email,
    )


def post_acs(api_client, response, relay_state=f"{FRONTEND}/all-workspaces"):
    return api_client.post(
        reverse("api:sso:saml:acs"),
        {"SAMLResponse": response, "RelayState": relay_state},
        format="multipart",
    )


def error_of(response):
    assert response.status_code == HTTP_302_FOUND
    assert response["Location"].startswith(f"{FRONTEND}/login/error")
    return query_of(response)["error"]


@pytest.mark.django_db
def test_login_redirects_to_the_identity_provider(api_client):
    create_provider()

    response = api_client.get(reverse("api:sso:saml:login"))

    assert response.status_code == HTTP_302_FOUND
    location = urlparse(response["Location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == (
        "https://idp.example.com/sso"
    )
    query = parse_qs(location.query)
    assert "SAMLRequest" in query
    assert query["RelayState"] == [f"{FRONTEND}/all-workspaces"]


@pytest.mark.django_db
def test_login_relay_state_carries_the_request_data(api_client):
    create_provider()

    response = api_client.get(
        reverse("api:sso:saml:login"),
        {
            "original": "/workspace/1",
            "language": "fr",
            "workspace_invitation_token": "abc",
            "email": "user@example.com",
        },
    )

    relay_state = urlparse(
        parse_qs(urlparse(response["Location"]).query)["RelayState"][0]
    )
    assert relay_state.path == "/workspace/1"
    assert parse_qs(relay_state.query) == {
        "language": ["fr"],
        "workspace_invitation_token": ["abc"],
    }


@pytest.mark.django_db
def test_login_drops_absolute_original_urls(api_client):
    create_provider()

    response = api_client.get(
        reverse("api:sso:saml:login"), {"original": "https://evil.example.org/x"}
    )

    relay_state = parse_qs(urlparse(response["Location"]).query)["RelayState"][0]
    assert relay_state == f"{FRONTEND}/all-workspaces"


@pytest.mark.django_db
def test_login_picks_the_provider_of_the_email_domain(api_client):
    create_provider("example.com")
    create_provider("other.com", idp=get_second_identity_provider())

    response = api_client.get(
        reverse("api:sso:saml:login"), {"email": "someone@other.com"}
    )
    assert response["Location"].startswith("https://idp.example.com/sso?")

    # The domain decides, there are two providers so one can't be guessed.
    response = api_client.get(reverse("api:sso:saml:login"))
    assert error_of(response) == "errorInvalidSamlRequest"

    response = api_client.get(
        reverse("api:sso:saml:login"), {"email": "someone@unknown.com"}
    )
    assert error_of(response) == "errorInvalidSamlRequest"


@pytest.mark.django_db
def test_login_without_provider_or_with_disabled_provider(api_client):
    response = api_client.get(reverse("api:sso:saml:login"))
    assert error_of(response) == "errorInvalidSamlRequest"

    create_provider(enabled=False)
    response = api_client.get(reverse("api:sso:saml:login"))
    assert error_of(response) == "errorInvalidSamlRequest"


@pytest.mark.django_db
def test_login_url_endpoint(api_client):
    create_provider()

    response = api_client.get(
        reverse("api:sso:saml:login_url"),
        {"email": "user@example.com", "original": "/workspace/1"},
    )

    assert response.status_code == HTTP_200_OK
    url = urlparse(response.json()["redirect_url"])
    assert url.path == "/api/sso/saml/login/"
    assert parse_qs(url.query) == {
        "email": ["user@example.com"],
        "original": ["/workspace/1"],
    }


@pytest.mark.django_db
def test_login_url_endpoint_without_matching_provider(api_client):
    create_provider()

    response = api_client.get(
        reverse("api:sso:saml:login_url"), {"email": "user@unknown.com"}
    )

    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_SAML_INVALID_LOGIN_REQUEST"


@pytest.mark.django_db
def test_acs_creates_the_user_and_logs_in(api_client):
    provider = create_provider()
    assert provider.is_verified is False

    response = post_acs(api_client, saml_response())

    assert response.status_code == HTTP_302_FOUND
    location = urlparse(response["Location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == (
        f"{FRONTEND}/all-workspaces"
    )
    query = query_of(response)
    assert query["token"]
    assert query["user_session"]

    user = User.objects.get(email="user@example.com")
    assert user.first_name == "Jane Doe"
    assert user.password == "" or not user.has_usable_password()
    provider.refresh_from_db()
    assert provider.is_verified is True
    assert provider.users.filter(id=user.id).exists()


@pytest.mark.django_db
def test_acs_applies_the_relay_state_data(api_client, data_fixture):
    create_provider()

    response = post_acs(
        api_client,
        saml_response(),
        relay_state=f"{FRONTEND}/workspace/1?language=fr",
    )

    assert response.status_code == HTTP_302_FOUND
    assert urlparse(response["Location"]).path == "/workspace/1"
    assert User.objects.get(email="user@example.com").profile.language == "fr"


@pytest.mark.django_db
def test_acs_accepts_the_workspace_invitation(api_client, data_fixture):
    create_provider()
    inviter = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=inviter)
    invitation = data_fixture.create_workspace_invitation(
        workspace=workspace, invited_by=inviter, email="user@example.com"
    )
    token = CoreHandler().get_workspace_invitation_signer().dumps(invitation.id)

    response = post_acs(
        api_client,
        saml_response(),
        relay_state=f"{FRONTEND}/all-workspaces?workspace_invitation_token={token}",
    )

    assert response.status_code == HTTP_302_FOUND
    user = User.objects.get(email="user@example.com")
    assert workspace.users.filter(id=user.id).exists()


@pytest.mark.django_db
def test_acs_keeps_the_redirect_on_the_frontend(api_client):
    create_provider()

    response = post_acs(
        api_client, saml_response(), relay_state="https://evil.example.org/steal"
    )

    assert response.status_code == HTTP_302_FOUND
    assert response["Location"].startswith(f"{FRONTEND}/all-workspaces?")


@pytest.mark.django_db
def test_acs_existing_user_of_another_provider(api_client, data_fixture):
    create_provider()
    data_fixture.create_user(email="user@example.com")

    response = post_acs(api_client, saml_response())

    assert error_of(response) == "errorDifferentProvider"


@pytest.mark.django_db
@override_settings(BASEROW_ALLOW_MULTIPLE_SSO_PROVIDERS_FOR_SAME_ACCOUNT=True)
def test_acs_existing_user_when_multiple_providers_are_allowed(
    api_client, data_fixture
):
    provider = create_provider()
    user = data_fixture.create_user(email="user@example.com")

    response = post_acs(api_client, saml_response())

    assert response.status_code == HTTP_302_FOUND
    assert query_of(response)["token"]
    assert provider.users.filter(id=user.id).exists()


@pytest.mark.django_db
def test_acs_existing_user_that_used_the_provider_before(api_client, data_fixture):
    provider = create_provider()
    user = data_fixture.create_user(email="user@example.com")
    provider.users.add(user)

    response = post_acs(api_client, saml_response())

    assert response.status_code == HTTP_302_FOUND
    assert query_of(response)["token"]


@pytest.mark.django_db
def test_acs_deactivated_user(api_client, data_fixture):
    provider = create_provider()
    user = data_fixture.create_user(email="user@example.com", is_active=False)
    provider.users.add(user)

    response = post_acs(api_client, saml_response())

    assert error_of(response) == "errorUserDeactivated"


@pytest.mark.django_db
def test_acs_signup_disabled(api_client):
    create_provider()
    instance_settings = CoreHandler().get_settings()
    instance_settings.allow_new_signups = False
    instance_settings.save()

    response = post_acs(api_client, saml_response())

    assert error_of(response) == "errorSignupDisabled"
    assert not User.objects.filter(email="user@example.com").exists()


@pytest.mark.django_db
def test_acs_response_of_an_unknown_identity_provider(api_client):
    create_provider()

    response = post_acs(api_client, saml_response(idp=get_second_identity_provider()))

    assert error_of(response) == "errorInvalidSamlResponse"


@pytest.mark.django_db
def test_acs_requires_the_exact_entity_id_of_the_provider(api_client):
    # The issuer of the response is only a part of what the metadata contains.
    provider = create_provider()
    idp = get_second_identity_provider()
    provider.metadata = idp.metadata.replace(
        'entityID="https://other-idp.example.com/metadata"',
        'entityID="https://other-idp.example.com/metadata/extra"',
    )
    provider.save()

    response = post_acs(api_client, saml_response(idp=idp))

    assert error_of(response) == "errorInvalidSamlResponse"


@pytest.mark.django_db
def test_acs_disabled_provider(api_client):
    create_provider(enabled=False)

    response = post_acs(api_client, saml_response())

    assert error_of(response) == "errorInvalidSamlResponse"


@pytest.mark.django_db
def test_acs_invalid_responses(api_client):
    create_provider()

    assert (
        error_of(post_acs(api_client, "not-base64-xml")) == "errorInvalidSamlResponse"
    )
    assert error_of(post_acs(api_client, "")) == "errorInvalidSamlResponse"

    response = api_client.post(reverse("api:sso:saml:acs"), {}, format="multipart")
    assert error_of(response) == "errorInvalidSamlResponse"


@pytest.mark.django_db
def test_acs_response_with_a_different_signature_is_refused(api_client):
    # The issuer matches the provider, but the signing key doesn't.
    create_provider()
    impostor = get_second_identity_provider()
    original_entity_id = impostor.entity_id
    impostor.entity_id = get_identity_provider().entity_id
    try:
        forged = saml_response(idp=impostor)
    finally:
        impostor.entity_id = original_entity_id

    response = post_acs(api_client, forged)

    assert error_of(response) == "errorInvalidSamlResponse"
    assert not User.objects.filter(email="user@example.com").exists()


@pytest.mark.django_db
def test_acs_invalid_relay_state_data(api_client):
    create_provider()

    response = post_acs(
        api_client,
        saml_response(),
        relay_state=f"{FRONTEND}/all-workspaces?language=not-a-language",
    )

    assert error_of(response) == "errorInvalidSamlResponse"


@pytest.mark.django_db
def test_acs_uses_the_configured_attribute_keys(api_client):
    create_provider(
        email_attr_key="mail", first_name_attr_key="givenName", last_name_attr_key=""
    )
    idp = get_identity_provider()
    response = post_acs(
        api_client,
        idp.create_response(
            ACS_URL, {"mail": "custom@example.com", "givenName": "Custom"}, "x"
        ),
    )

    assert response.status_code == HTTP_302_FOUND
    assert User.objects.get(email="custom@example.com").first_name == "Custom"


@pytest.mark.django_db
def test_acs_name_falls_back_to_the_email(api_client):
    create_provider(first_name_attr_key="", last_name_attr_key="")

    response = post_acs(api_client, saml_response())

    assert response.status_code == HTTP_302_FOUND
    assert User.objects.get(email="user@example.com").first_name == "user@example.com"


@pytest.mark.django_db
def test_acs_without_an_email_attribute(api_client):
    create_provider(email_attr_key="not-sent")

    response = post_acs(api_client, saml_response())

    assert error_of(response) == "errorInvalidSamlResponse"


@pytest.mark.django_db
def test_saml_login_options(api_client):
    response = api_client.get(reverse("api:auth_provider:login_options"))
    assert "saml" not in response.json()

    create_provider("example.com")
    response = api_client.get(reverse("api:auth_provider:login_options"))
    saml = response.json()["saml"]
    assert saml == {
        "type": "saml",
        "domain_required": False,
        "default_redirect_url": f"{settings.PUBLIC_BACKEND_URL}/api/sso/saml/login/",
    }

    create_provider("other.com", idp=get_second_identity_provider())
    response = api_client.get(reverse("api:auth_provider:login_options"))
    saml = response.json()["saml"]
    assert saml["domain_required"] is True
    assert saml["default_redirect_url"] == f"{FRONTEND}/login/saml"


@pytest.mark.django_db
def test_saml_login_options_hide_disabled_providers(api_client):
    create_provider("example.com", enabled=False)

    response = api_client.get(reverse("api:auth_provider:login_options"))

    assert "saml" not in response.json()


@pytest.mark.django_db
def test_acs_refuses_an_email_outside_the_domain_of_the_provider(api_client):
    create_provider(domain="example.com")

    response = post_acs(api_client, saml_response(email="victim@other.com"))

    assert error_of(response) == "errorInvalidSamlResponse"
    assert not User.objects.filter(email="victim@other.com").exists()


@pytest.mark.django_db
def test_acs_accepts_the_domain_in_any_case(api_client):
    create_provider(domain="Example.COM")

    response = post_acs(api_client, saml_response(email="User@EXAMPLE.com"))

    assert response.status_code == HTTP_302_FOUND
    assert query_of(response)["token"]


@pytest.mark.django_db
def test_acs_refuses_a_response_that_is_posted_twice(api_client):
    create_provider()
    response = saml_response()

    first = post_acs(api_client, response)
    second = post_acs(api_client, response)

    assert query_of(first)["token"]
    assert error_of(second) == "errorInvalidSamlResponse"
    # A new assertion of the same user is fine.
    assert query_of(post_acs(api_client, saml_response()))["token"]
