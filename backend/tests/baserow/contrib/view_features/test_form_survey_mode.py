from django.shortcuts import reverse

import pytest
from rest_framework.status import HTTP_200_OK, HTTP_400_BAD_REQUEST

from baserow.contrib.database.views.models import FormView
from baserow.contrib.database.views.registries import form_view_mode_registry


def test_survey_mode_is_registered():
    assert form_view_mode_registry.get_types() == ["form", "survey"]
    assert form_view_mode_registry.get_default_choice() == "form"
    assert ("survey", "survey") in form_view_mode_registry.get_choices()


@pytest.mark.django_db
def test_create_and_update_survey_form(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)

    response = api_client.post(
        reverse("api:database:views:list", kwargs={"table_id": table.id}),
        {"name": "Survey", "type": "form", "mode": "survey"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["mode"] == "survey"
    form = FormView.objects.get(id=response.json()["id"])
    assert form.mode == "survey"

    url = reverse("api:database:views:item", kwargs={"view_id": form.id})
    response = api_client.patch(
        url, {"mode": "form"}, format="json", HTTP_AUTHORIZATION=f"JWT {token}"
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["mode"] == "form"

    response = api_client.patch(
        url, {"mode": "survey"}, format="json", HTTP_AUTHORIZATION=f"JWT {token}"
    )
    assert response.json()["mode"] == "survey"


@pytest.mark.django_db
def test_invalid_form_mode_is_rejected(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    form = data_fixture.create_form_view(table=table)

    response = api_client.patch(
        reverse("api:database:views:item", kwargs={"view_id": form.id}),
        {"mode": "carousel"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"


@pytest.mark.django_db
def test_public_survey_form_is_submitted_like_a_form(api_client, data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    field = data_fixture.create_text_field(table=table, name="Answer")
    form = data_fixture.create_form_view(table=table, public=True, mode="survey")
    data_fixture.create_form_view_field_option(form, field, enabled=True)

    response = api_client.post(
        reverse("api:database:views:form:submit", kwargs={"slug": form.slug}),
        {f"field_{field.id}": "yes"},
        format="json",
    )
    assert response.status_code == HTTP_200_OK
    assert table.get_model().objects.count() == 1
