from django.urls import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
)

from baserow.contrib.sso.models import (
    LocalBaserowPasswordAppAuthProvider,
    LocalBaserowUserSource,
)
from baserow.core.handler import CoreHandler
from baserow.core.user_sources.handler import UserSourceHandler

from .helpers import setup_user_source


def auth(data):
    return {"HTTP_AUTHORIZATION": f"JWT {data['token']}"}


@pytest.mark.django_db
def test_create_user_source_with_a_password_provider(api_client, data_fixture):
    data = setup_user_source(data_fixture, with_provider=False)
    data["user_source"].delete()

    response = api_client.post(
        reverse("api:user_sources:list", kwargs={"application_id": data["builder"].id}),
        {
            "type": "local_baserow",
            "name": "Users",
            "integration_id": data["integration"].id,
            "table_id": data["table"].id,
            "email_field_id": data["email_field"].id,
            "name_field_id": data["name_field"].id,
            "auth_providers": [
                {
                    "type": "local_baserow_password",
                    "password_field_id": data["password_field"].id,
                }
            ],
        },
        format="json",
        **auth(data),
    )

    assert response.status_code == HTTP_200_OK, response.json()
    body = response.json()
    assert body["type"] == "local_baserow"
    assert body["table_id"] == data["table"].id
    assert body["email_field_id"] == data["email_field"].id
    assert body["role_field_id"] is None
    assert body["auth_providers"][0]["type"] == "local_baserow_password"
    assert body["auth_providers"][0]["password_field_id"] == data["password_field"].id
    assert body["auth_providers"][0]["is_configured"] is True
    assert LocalBaserowPasswordAppAuthProvider.objects.count() == 1


@pytest.mark.django_db
def test_create_user_source_validation_errors(api_client, data_fixture):
    data = setup_user_source(data_fixture, with_provider=False)
    url = reverse(
        "api:user_sources:list", kwargs={"application_id": data["builder"].id}
    )

    response = api_client.post(
        url,
        {
            "type": "local_baserow",
            "name": "Users",
            "integration_id": data["integration"].id,
            "table_id": 99999,
        },
        format="json",
        **auth(data),
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"
    assert response.json()["detail"]["table_id"][0]["code"] == "invalid_table"

    # Providers are checked while the user source is created.
    response = api_client.post(
        url,
        {
            "type": "local_baserow",
            "name": "Users 2",
            "integration_id": data["integration"].id,
            "table_id": data["table"].id,
            "auth_providers": [
                {"type": "local_baserow_password", "password_field_id": 99999}
            ],
        },
        format="json",
        **auth(data),
    )
    assert response.status_code == HTTP_400_BAD_REQUEST, response.json()
    assert "password_field_id" in str(response.json()["detail"])


@pytest.mark.django_db
def test_update_user_source_changing_table_clears_the_fields(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    new_table, _, _ = data_fixture.build_table(
        user=data["user"],
        database=data["database"],
        columns=[("Mail", "text"), ("Name", "text")],
        rows=[],
    )

    response = api_client.patch(
        reverse(
            "api:user_sources:item", kwargs={"user_source_id": data["user_source"].id}
        ),
        {"table_id": new_table.id},
        format="json",
        **auth(data),
    )

    assert response.status_code == HTTP_200_OK, response.json()
    body = response.json()
    assert body["table_id"] == new_table.id
    assert body["email_field_id"] is None
    assert body["name_field_id"] is None
    assert body["auth_providers"][0]["password_field_id"] is None
    assert body["auth_providers"][0]["is_configured"] is False


@pytest.mark.django_db
def test_delete_undo_and_redo_user_source(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    session_id = "test-session"
    user_source_id = data["user_source"].id
    url = reverse("api:user_sources:item", kwargs={"user_source_id": user_source_id})

    response = api_client.delete(
        url, format="json", HTTP_CLIENTSESSIONID=session_id, **auth(data)
    )
    assert response.status_code == HTTP_204_NO_CONTENT
    assert not LocalBaserowUserSource.objects.filter(id=user_source_id).exists()

    response = api_client.patch(
        reverse("api:user:undo"),
        {"scopes": {"application": data["builder"].id}},
        format="json",
        HTTP_CLIENTSESSIONID=session_id,
        **auth(data),
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert LocalBaserowUserSource.objects.filter(id=user_source_id).exists()

    response = api_client.patch(
        reverse("api:user:redo"),
        {"scopes": {"application": data["builder"].id}},
        format="json",
        HTTP_CLIENTSESSIONID=session_id,
        **auth(data),
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert not LocalBaserowUserSource.objects.filter(id=user_source_id).exists()


@pytest.mark.django_db
def test_list_roles_and_users(api_client, data_fixture):
    data = setup_user_source(data_fixture)

    response = api_client.get(
        reverse(
            "api:user_sources:list_roles",
            kwargs={"application_id": data["builder"].id},
        ),
        **auth(data),
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert "Admin" in str(response.json())

    response = api_client.get(
        reverse(
            "api:user_sources:list_user_source_users",
            kwargs={"application_id": data["builder"].id},
        ),
        **auth(data),
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert "admin@example.com" in str(response.json())


@pytest.mark.django_db
def test_login_with_password_and_refresh(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    url = reverse(
        "api:user_sources:token_auth", kwargs={"user_source_id": data["user_source"].id}
    )

    response = api_client.post(
        url,
        {"email": "member@example.com", "password": "member-password"},
        format="json",
        **auth(data),
    )

    assert response.status_code == HTTP_200_OK, response.json()
    body = response.json()
    assert body["access_token"]
    assert body["refresh_token"]

    response = api_client.post(
        reverse("api:user_sources:token_refresh"),
        {"refresh_token": body["refresh_token"]},
        format="json",
        **auth(data),
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["access_token"]


@pytest.mark.django_db
def test_login_with_wrong_credentials(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    url = reverse(
        "api:user_sources:token_auth", kwargs={"user_source_id": data["user_source"].id}
    )

    for payload in (
        {"email": "member@example.com", "password": "nope"},
        {"email": "unknown@example.com", "password": "member-password"},
    ):
        response = api_client.post(url, payload, format="json", **auth(data))
        assert response.status_code == HTTP_401_UNAUTHORIZED, response.json()


@pytest.mark.django_db
def test_login_without_a_configured_password_provider(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    data["provider"].password_field = None
    data["provider"].save()

    response = api_client.post(
        reverse(
            "api:user_sources:token_auth",
            kwargs={"user_source_id": data["user_source"].id},
        ),
        {"email": "member@example.com", "password": "member-password"},
        format="json",
        **auth(data),
    )

    assert response.status_code >= 400


@pytest.mark.django_db
def test_force_token_auth_requires_editor_rights(api_client, data_fixture):
    data = setup_user_source(data_fixture)
    user_source = UserSourceHandler().get_user_source(data["user_source"].id)
    user = user_source.get_type().get_user(user_source, email="admin@example.com")
    url = reverse(
        "api:user_sources:force_token_auth",
        kwargs={"user_source_id": data["user_source"].id},
    )

    response = api_client.post(url, {"user_id": user.id}, format="json", **auth(data))
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["access_token"]

    _, stranger_token = data_fixture.create_user_and_token()
    response = api_client.post(
        url,
        {"user_id": user.id},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {stranger_token}",
    )
    assert response.status_code >= 400


@pytest.mark.django_db
def test_duplicating_the_application_duplicates_the_user_sources(data_fixture):
    data = setup_user_source(data_fixture)

    duplicated = CoreHandler().duplicate_application(data["user"], data["builder"])

    sources = list(UserSourceHandler().get_user_sources(duplicated.specific))
    assert len(sources) == 1
    source = sources[0].specific
    assert source.get_type().type == "local_baserow"
    assert source.id != data["user_source"].id
    providers = [p.specific for p in source.auth_providers.all()]
    assert [p.get_type().type for p in providers] == ["local_baserow_password"]
