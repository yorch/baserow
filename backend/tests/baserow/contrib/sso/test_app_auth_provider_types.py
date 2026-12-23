from django.urls import reverse

import pytest
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.status import HTTP_200_OK, HTTP_400_BAD_REQUEST

from baserow.contrib.builder.api.domains.serializers import (
    PolymorphicPublicUserSourceSerializer,
)
from baserow.contrib.sso.models import (
    LocalBaserowPasswordAppAuthProvider,
    OpenIdConnectAppAuthProviderModel,
    SamlAppAuthProviderModel,
)
from baserow.core.app_auth_providers.registries import app_auth_provider_type_registry
from baserow.core.user_sources.handler import UserSourceHandler

from .helpers import setup_user_source
from .saml_helpers import get_identity_provider


def auth(data):
    return {"HTTP_AUTHORIZATION": f"JWT {data['token']}"}


def error_codes(exc: DRFValidationError):
    return {key: [e.code for e in errors] for key, errors in exc.detail.items()}


@pytest.mark.django_db
def test_types_are_registered_with_their_compatibility():
    for name in ("local_baserow_password", "saml", "openid_connect"):
        provider_type = app_auth_provider_type_registry.get(name)
        assert provider_type.compatible_user_source_types == ["local_baserow"]


@pytest.mark.django_db
def test_password_provider_accepts_a_password_field(data_fixture):
    data = setup_user_source(data_fixture, with_provider=False)
    provider_type = app_auth_provider_type_registry.get("local_baserow_password")

    values = provider_type.prepare_values(
        {
            "user_source": data["user_source"],
            "password_field_id": data["password_field"].id,
        },
        data["user"],
    )

    assert values["password_field"].id == data["password_field"].id


@pytest.mark.django_db
def test_password_provider_field_validation(data_fixture):
    data = setup_user_source(data_fixture, with_provider=False)
    provider_type = app_auth_provider_type_registry.get("local_baserow_password")
    foreign_field = data_fixture.create_password_field()

    def codes(field_id, user_source=data["user_source"]):
        with pytest.raises(DRFValidationError) as exc:
            provider_type.prepare_values(
                {"user_source": user_source, "password_field_id": field_id},
                data["user"],
            )
        return error_codes(exc.value)

    assert codes(99999) == {"password_field_id": ["invalid_field"]}
    assert codes(foreign_field.id) == {"password_field_id": ["invalid_field"]}
    # Another type of field of the right table can't be used.
    assert codes(data["name_field"].id) == {"password_field_id": ["invalid_field"]}

    data["user_source"].table = None
    data["user_source"].save()
    assert codes(data["password_field"].id) == {"password_field_id": ["missing_table"]}


@pytest.mark.django_db
def test_password_provider_can_be_cleared(data_fixture):
    data = setup_user_source(data_fixture)
    provider_type = app_auth_provider_type_registry.get("local_baserow_password")

    values = provider_type.prepare_values(
        {"password_field_id": None}, data["user"], data["provider"]
    )

    assert values["password_field"] is None


@pytest.mark.django_db
def test_only_one_password_provider_per_user_source(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    provider_type = app_auth_provider_type_registry.get("local_baserow_password")

    assert (
        provider_type.can_create_new_providers(user_source=data["user_source"]) is False
    )
    other = setup_user_source(data_fixture, with_provider=False)
    assert provider_type.can_create_new_providers(user_source=other["user_source"])


@pytest.mark.django_db
def test_password_provider_is_configured_flag(data_fixture):
    data = setup_user_source(data_fixture)
    provider = data["provider"]
    assert provider.is_configured is True

    provider.password_field = None
    assert provider.is_configured is False


@pytest.mark.django_db
def test_password_provider_authenticate(data_fixture):
    data = setup_user_source(data_fixture)
    provider_type = app_auth_provider_type_registry.get("local_baserow_password")
    provider = LocalBaserowPasswordAppAuthProvider.objects.get(id=data["provider"].id)

    user = provider_type.authenticate(provider, "Admin@Example.com", "admin-password")
    assert user.username == "Admin User"

    for email, password in (
        ("admin@example.com", "wrong"),
        ("admin@example.com", ""),
        ("unknown@example.com", "admin-password"),
        ("", ""),
    ):
        with pytest.raises(AuthenticationFailed) as exc:
            provider_type.authenticate(provider, email, password)
        assert exc.value.get_codes() == "invalid_credentials"


@pytest.mark.django_db
def test_password_provider_never_signs_in_through_an_identity_provider(data_fixture):
    data = setup_user_source(data_fixture)
    provider_type = app_auth_provider_type_registry.get("local_baserow_password")

    assert provider_type.get_or_create_user_and_sign_in(data["provider"], {}) is None


@pytest.mark.django_db
def test_changing_the_table_of_the_user_source_clears_the_password_field(
    data_fixture,
):
    data = setup_user_source(data_fixture)
    new_table, _, _ = data_fixture.build_table(
        user=data["user"],
        database=data["database"],
        columns=[("Mail", "text"), ("Name", "text"), ("Pass", "password")],
        rows=[],
    )
    user_source = UserSourceHandler().get_user_source(data["user_source"].id)
    provider_type = app_auth_provider_type_registry.get("local_baserow_password")
    data["user_source"].table = new_table
    data["user_source"].save()

    provider_type.after_user_source_update(
        data["user"],
        LocalBaserowPasswordAppAuthProvider.objects.get(id=data["provider"].id),
        UserSourceHandler().get_user_source(user_source.id).specific,
    )

    assert (
        LocalBaserowPasswordAppAuthProvider.objects.get(
            id=data["provider"].id
        ).password_field_id
        is None
    )


@pytest.mark.django_db
def test_provider_creation_through_the_api_checks_the_compatibility(
    api_client, data_fixture
):
    data = setup_user_source(data_fixture, with_provider=False)

    response = api_client.post(
        reverse("api:user_sources:list", kwargs={"application_id": data["builder"].id}),
        {
            "type": "local_baserow",
            "name": "Users",
            "integration_id": data["integration"].id,
            "auth_providers": [
                {"type": "local_baserow_password"},
                {"type": "local_baserow_password"},
            ],
        },
        format="json",
        **auth(data),
    )

    # Two password providers for the same user source are refused.
    assert response.status_code == HTTP_400_BAD_REQUEST, response.json()


@pytest.mark.django_db
def test_saml_provider_domain_must_be_unique_per_user_source(data_fixture):
    data = setup_user_source(data_fixture)
    provider_type = app_auth_provider_type_registry.get("saml")
    idp = get_identity_provider()
    SamlAppAuthProviderModel.objects.create(
        user_source=data["user_source"], domain="example.com", metadata=idp.metadata
    )

    with pytest.raises(DRFValidationError) as exc:
        provider_type.prepare_values(
            {"user_source": data["user_source"], "domain": "example.com"},
            data["user"],
        )
    assert error_codes(exc.value) == {"domain": ["duplicate_domain"]}

    # Other domains, a missing domain and another user source are fine.
    provider_type.prepare_values(
        {"user_source": data["user_source"], "domain": "other.com"}, data["user"]
    )
    provider_type.prepare_values({"user_source": data["user_source"]}, data["user"])
    other = setup_user_source(data_fixture)
    provider_type.prepare_values(
        {"user_source": other["user_source"], "domain": "example.com"}, data["user"]
    )


@pytest.mark.django_db
def test_saml_provider_can_keep_its_own_domain_on_update(data_fixture):
    data = setup_user_source(data_fixture)
    provider_type = app_auth_provider_type_registry.get("saml")
    provider = SamlAppAuthProviderModel.objects.create(
        user_source=data["user_source"],
        domain="example.com",
        metadata=get_identity_provider().metadata,
    )

    values = provider_type.prepare_values(
        {"domain": "example.com"}, data["user"], provider
    )

    assert values["domain"] == "example.com"


@pytest.mark.django_db
def test_saml_provider_metadata_change_resets_verification(data_fixture):
    data = setup_user_source(data_fixture)
    provider = SamlAppAuthProviderModel.objects.create(
        user_source=data["user_source"],
        metadata=get_identity_provider().metadata,
        is_verified=True,
    )

    provider.save()
    provider.refresh_from_db()
    assert provider.is_verified is True

    provider.metadata = get_identity_provider().metadata.replace("IDPSSO", "IDPSSO ")
    provider.save()
    provider.refresh_from_db()
    assert provider.is_verified is False


@pytest.mark.django_db
def test_openid_connect_base_url_is_unique_per_user_source(data_fixture):
    data = setup_user_source(data_fixture)
    provider_type = app_auth_provider_type_registry.get("openid_connect")
    OpenIdConnectAppAuthProviderModel.objects.create(
        user_source=data["user_source"],
        name="One",
        base_url="https://oidc.example.com",
        client_id="a",
        secret="b",
    )

    with provider_type.apply_patch_pytest():
        with pytest.raises(DRFValidationError) as exc:
            provider_type.prepare_values(
                {
                    "user_source": data["user_source"],
                    "base_url": "https://OIDC.example.com/",
                },
                data["user"],
            )
        assert error_codes(exc.value) == {"base_url": ["duplicate_url"]}

        values = provider_type.prepare_values(
            {
                "user_source": data["user_source"],
                "base_url": "https://other.example.com/",
            },
            data["user"],
        )
        assert values["base_url"] == "https://other.example.com"
        assert values["authorization_url"] == "http://example.com/authorize"


@pytest.mark.django_db
def test_openid_connect_discovery_failure(data_fixture):
    from unittest.mock import patch

    from baserow.contrib.sso.exceptions import InvalidProviderUrl

    data = setup_user_source(data_fixture)
    provider_type = app_auth_provider_type_registry.get("openid_connect")

    with patch(
        "baserow.contrib.sso.app_auth_provider_types.discover_openid_configuration",
        side_effect=InvalidProviderUrl(),
    ):
        with pytest.raises(DRFValidationError) as exc:
            provider_type.prepare_values(
                {
                    "user_source": data["user_source"],
                    "base_url": "https://x.example.com",
                },
                data["user"],
            )

    assert error_codes(exc.value) == {"base_url": ["invalid_url"]}


@pytest.mark.django_db
def test_sensitive_fields_are_exported_only_when_requested(data_fixture):
    data = setup_user_source(data_fixture)
    provider = OpenIdConnectAppAuthProviderModel.objects.create(
        user_source=data["user_source"],
        name="OIDC",
        base_url="https://oidc.example.com",
        client_id="client",
        secret="very-secret",
    )
    provider_type = provider.get_type()

    assert "secret" in provider_type.sensitive_fields
    assert provider_type.export_serialized(provider)["secret"] == "very-secret"


@pytest.mark.django_db
def test_user_source_serializes_the_providers_with_their_public_fields(
    api_client, data_fixture
):
    data = setup_user_source(data_fixture)
    OpenIdConnectAppAuthProviderModel.objects.create(
        user_source=data["user_source"],
        name="OIDC",
        base_url="https://oidc.example.com",
        client_id="client",
        secret="very-secret",
    )

    response = api_client.get(
        reverse("api:user_sources:list", kwargs={"application_id": data["builder"].id}),
        **auth(data),
    )

    assert response.status_code == HTTP_200_OK, response.json()
    providers = {p["type"]: p for p in response.json()[0]["auth_providers"]}
    assert set(providers) == {"local_baserow_password", "openid_connect"}
    assert providers["openid_connect"]["secret"] == "very-secret"


@pytest.mark.django_db
def test_public_serializer_exposes_only_the_public_provider_fields(data_fixture):
    data = setup_user_source(data_fixture)
    SamlAppAuthProviderModel.objects.create(
        user_source=data["user_source"],
        domain="example.com",
        metadata="<EntityDescriptor/>",
    )

    serialized = PolymorphicPublicUserSourceSerializer(data["user_source"]).data
    providers = {
        provider["type"]: provider for provider in serialized["auth_providers"]
    }

    assert set(providers) == {"local_baserow_password", "saml"}
    password = providers["local_baserow_password"]
    assert password["is_configured"] is True
    assert "password_field_id" not in password
    saml = providers["saml"]
    assert saml["domain"] == "example.com"
    assert "metadata" not in saml
    assert "is_verified" not in saml
