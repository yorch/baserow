from datetime import datetime, timezone

from django.shortcuts import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
)


def _auth(token):
    return {"HTTP_AUTHORIZATION": f"JWT {token}"}


def _setup(data_fixture, extra, **view_kwargs):
    user, token = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    text = data_fixture.create_text_field(table=table, primary=True)
    start = data_fixture.create_date_field(table=table, name="Start")
    end = data_fixture.create_date_field(table=table, name="End")
    view = extra.create_timeline_view(
        table=table, start_date_field=start, end_date_field=end, **view_kwargs
    )
    model = table.get_model()
    rows = [
        model.objects.create(
            **{
                f"field_{text.id}": name,
                f"field_{start.id}": datetime(2023, 1, i + 1, tzinfo=timezone.utc),
                f"field_{end.id}": datetime(2023, 1, i + 3, tzinfo=timezone.utc),
            }
        )
        for i, name in enumerate(["a", "b", "c"])
    ]
    rows.append(model.objects.create(**{f"field_{text.id}": "nodates"}))
    return user, token, table, text, start, end, view, rows


@pytest.mark.django_db
def test_timeline_list_rows(api_client, data_fixture, extra):
    user, token, table, text, start, end, view, rows = _setup(data_fixture, extra)
    url = reverse("api:database:views:timeline:list", kwargs={"view_id": view.id})
    response = api_client.get(
        f"{url}?limit=2&include=field_options,row_metadata", **_auth(token)
    )
    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["count"] == 4
    assert len(body["results"]) == 2
    assert set(body["field_options"].keys()) == {
        str(text.id),
        str(start.id),
        str(end.id),
    }
    assert "row_metadata" in body

    response = api_client.get(f"{url}?count=1", **_auth(token))
    assert response.json() == {"count": 4}

    # Rows without dates are returned too and ordering works.
    response = api_client.get(f"{url}?order_by=-field_{text.id}", **_auth(token))
    names = [r[f"field_{text.id}"] for r in response.json()["results"]]
    assert names == ["nodates", "c", "b", "a"]

    response = api_client.get(f"{url}?search=nodates", **_auth(token))
    assert response.json()["count"] == 1

    response = api_client.get(f"{url}?exclude_fields=field_{start.id}", **_auth(token))
    assert f"field_{start.id}" not in response.json()["results"][0]

    response = api_client.get(
        f"{url}?filter__field_{text.id}__contains=a", **_auth(token)
    )
    assert response.json()["count"] == 2  # "a" and "nodates"


@pytest.mark.django_db
def test_timeline_view_sorts_and_filters(api_client, data_fixture, extra):
    user, token, table, text, start, end, view, rows = _setup(data_fixture, extra)
    url = reverse("api:database:views:timeline:list", kwargs={"view_id": view.id})
    data_fixture.create_view_sort(view=view, field=text, order="DESC")
    data_fixture.create_view_filter(view=view, field=text, type="contains", value="a")
    response = api_client.get(url, **_auth(token))
    names = [r[f"field_{text.id}"] for r in response.json()["results"]]
    assert names == ["nodates", "a"]


@pytest.mark.django_db
def test_timeline_errors(api_client, data_fixture, extra):
    user, token, table, text, start, end, view, rows = _setup(data_fixture, extra)
    url = reverse("api:database:views:timeline:list", kwargs={"view_id": 99999})
    response = api_client.get(url, **_auth(token))
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_TIMELINE_DOES_NOT_EXIST"

    other = extra.create_timeline_view()
    url = reverse("api:database:views:timeline:list", kwargs={"view_id": other.id})
    response = api_client.get(url, **_auth(token))
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"

    invalid = extra.create_timeline_view(table=table, start_date_field=start)
    url = reverse("api:database:views:timeline:list", kwargs={"view_id": invalid.id})
    response = api_client.get(url, **_auth(token))
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS"

    incompatible_end = data_fixture.create_date_field(
        table=table, date_include_time=True
    )
    mismatch = extra.create_timeline_view(
        table=table, start_date_field=start, end_date_field=incompatible_end
    )
    url = reverse("api:database:views:timeline:list", kwargs={"view_id": mismatch.id})
    response = api_client.get(url, **_auth(token))
    assert response.json()["error"] == "ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS"

    # A date field converted to a non date field can no longer be used.
    from baserow.contrib.database.fields.handler import FieldHandler

    FieldHandler().update_field(user, end, new_type_name="text")
    view.refresh_from_db()
    url = reverse("api:database:views:timeline:list", kwargs={"view_id": view.id})
    response = api_client.get(url, **_auth(token))
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_INCOMPATIBLE_FIELD"


@pytest.mark.django_db
def test_timeline_public(api_client, data_fixture, extra):
    user, token, table, text, start, end, view, rows = _setup(
        data_fixture, extra, public=True
    )
    hidden = data_fixture.create_text_field(table=table, name="Secret")
    url = reverse("api:database:views:timeline:public_rows", kwargs={"slug": view.slug})

    response = api_client.get(f"{url}?include=field_options")
    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["count"] == 4
    assert f"field_{hidden.id}" not in body["results"][0]
    assert str(hidden.id) not in body["field_options"]
    assert f"field_{start.id}" in body["results"][0]

    response = api_client.get(f"{url}?filter__field_{hidden.id}__contains=x")
    assert response.status_code == HTTP_400_BAD_REQUEST

    response = api_client.get(f"{url}?order_by=-field_{text.id}")
    assert response.json()["results"][0][f"field_{text.id}"] == "nodates"

    # Searching only considers visible fields.
    model = table.get_model()
    model.objects.create(**{f"field_{hidden.id}": "classified"})
    response = api_client.get(f"{url}?search=classified")
    assert response.json()["count"] == 0

    response = api_client.get(f"{url}?count=1")
    assert response.json()["count"] == 5

    data_fixture.create_view_sort(view=view, field=text, order="DESC")
    response = api_client.get(f"{url}")
    assert response.json()["results"][0][f"field_{text.id}"] == "nodates"


@pytest.mark.django_db
def test_timeline_public_invalid_settings(api_client, data_fixture, extra):
    view = extra.create_timeline_view(public=True)
    url = reverse("api:database:views:timeline:public_rows", kwargs={"slug": view.slug})
    response = api_client.get(url)
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS"
